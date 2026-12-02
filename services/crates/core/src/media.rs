//! Product photos: shrunk here, stored wherever `Blobs` points (a disk or Cloudflare R2).
use crate::{Error, Result, Store, contract, knowledge::Hit, search::tokens, tenant::Tenant};
use async_trait::async_trait;
use image::{DynamicImage, ImageDecoder, ImageReader, Limits, codecs::jpeg::JpegEncoder, imageops::FilterType};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{io::Cursor, sync::Arc};

/// Longest side after shrinking. Sharp on a phone, about 150-300 KB as JPEG.
pub const MAX_SIDE: u32 = 1280;
pub const QUALITY: u8 = 80;
/// What a shop owner's phone can send. Bigger files are refused before decoding.
pub const MAX_UPLOAD: usize = 15_000_000;
/// Decoding a 30 MP photo needs about 120 MB; the whole server has 512 MB.
const MAX_PIXELS: u64 = 30_000_000;
const MAX_PHOTOS: usize = 2_000;

#[async_trait]
pub trait Blobs: Send + Sync {
    async fn put(&self, key: &str, bytes: Vec<u8>, content_type: &str) -> Result<()>;
    async fn delete(&self, key: &str) -> Result<()>;
    /// Where WhatsApp can download it.
    fn url(&self, key: &str) -> String;
    /// For storage that has no public address of its own (the local disk).
    async fn get(&self, _key: &str) -> Result<Option<Vec<u8>>> {
        Ok(None)
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Photo {
    pub product: String,
    pub key: String,
    pub url: String,
    pub bytes: usize,
    pub width: u32,
    pub height: u32,
    /// Size of what was uploaded, so the owner can see what shrinking saved.
    pub original_bytes: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Shrunk {
    pub jpeg: Vec<u8>,
    pub width: u32,
    pub height: u32,
}

/// Any JPEG, PNG or WebP into a small JPEG: turned upright, at most `MAX_SIDE` wide or tall, with no
/// metadata left in it (phone photos carry the place they were taken).
pub fn shrink(input: &[u8]) -> Result<Shrunk> {
    let bad = |why: &str| Error::Invalid(why.into());
    if input.len() > MAX_UPLOAD {
        return Err(bad("Please send a photo under 15 MB."));
    }
    let mut reader = ImageReader::new(Cursor::new(input))
        .with_guessed_format()
        .map_err(|_| bad("That file couldn't be read."))?;
    match reader.format() {
        // The JPEG decoder fills a cut-off photo with grey instead of failing, so check for its end marker.
        Some(image::ImageFormat::Jpeg) if !jpeg_complete(input) => return Err(bad("That photo didn't arrive whole. Please send it again.")),
        Some(image::ImageFormat::Jpeg | image::ImageFormat::Png | image::ImageFormat::WebP) => {}
        _ => return Err(bad("Please send a JPEG, PNG or WebP photo.")),
    }
    let mut limits = Limits::default();
    // No limit per side: a 13000 x 1000 panorama is fine. The pixel count below is what costs memory.
    limits.max_alloc = Some(MAX_PIXELS * 4 + 16_000_000);
    reader.limits(limits);
    let mut decoder = reader.into_decoder().map_err(|_| bad("That photo is damaged or too large."))?;
    let (w, h) = decoder.dimensions();
    if u64::from(w) * u64::from(h) > MAX_PIXELS {
        return Err(bad("That photo has too many pixels. Please send one under 30 megapixels."));
    }
    let upright = decoder.orientation().map_err(|_| bad("That photo is damaged."))?;
    let mut img = DynamicImage::from_decoder(decoder).map_err(|_| bad("That photo is damaged or too large."))?;
    img.apply_orientation(upright);
    if img.width().max(img.height()) > MAX_SIDE {
        img = img.resize(MAX_SIDE, MAX_SIDE, FilterType::CatmullRom);
    }
    let rgb = flatten(img);
    let mut jpeg = vec![];
    JpegEncoder::new_with_quality(&mut jpeg, QUALITY)
        .encode_image(&rgb)
        .map_err(|e| Error::Storage(format!("jpeg: {e}")))?;
    Ok(Shrunk { jpeg, width: rgb.width(), height: rgb.height() })
}

fn jpeg_complete(b: &[u8]) -> bool {
    let end = b.iter().rposition(|x| *x != 0).map_or(0, |i| i + 1); // some cameras pad with zeros
    b[..end].ends_with(&[0xFF, 0xD9])
}

/// Transparent parts become white, as on a catalogue page.
fn flatten(img: DynamicImage) -> image::RgbImage {
    if !img.color().has_alpha() {
        return img.into_rgb8();
    }
    let rgba = img.into_rgba8();
    image::RgbImage::from_fn(rgba.width(), rgba.height(), |x, y| {
        let p = rgba.get_pixel(x, y).0;
        let a = u16::from(p[3]);
        let mix = |c: u8| ((u16::from(c) * a + 255 * (255 - a)) / 255) as u8;
        image::Rgb([mix(p[0]), mix(p[1]), mix(p[2])])
    })
}

/// One product's id, used for its record and its file name: readable ASCII words plus a digest of the whole
/// name. Case and spacing don't change it, but "Kurti A+B" and "Kurti A-B" or "कुर्ती" and "कुर्ता" get different ids.
pub fn slug(product: &str) -> String {
    let canonical = product.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase();
    if canonical.is_empty() {
        return String::new();
    }
    let words: String = tokens(&canonical)
        .iter()
        .map(|w| w.chars().filter(|c| c.is_ascii_alphanumeric()).collect::<String>())
        .filter(|w| !w.is_empty())
        .collect::<Vec<_>>()
        .join("-")
        .chars()
        .take(48)
        .collect();
    let digest: String = Sha256::digest(canonical.as_bytes()).iter().take(4).map(|b| format!("{b:02x}")).collect();
    format!("{}-{digest}", if words.is_empty() { "p" } else { words.trim_end_matches('-') })
}

pub struct Photos {
    store: Arc<dyn Store>,
    blobs: Arc<dyn Blobs>,
    /// One photo is decoded at a time, so ten uploads at once can't run the server out of memory.
    gate: Arc<tokio::sync::Semaphore>,
    /// Held from reading a product's record to deleting its old file, so two replacements can't
    /// delete the file the other one just stored.
    writing: tokio::sync::Mutex<()>,
}

impl Photos {
    pub fn new(store: Arc<dyn Store>, blobs: Arc<dyn Blobs>) -> Self {
        Self { store, blobs, gate: Arc::new(tokio::sync::Semaphore::new(1)), writing: Default::default() }
    }

    /// Replace the photo of one product.
    pub async fn put(&self, t: &Tenant, product: &str, upload: &[u8]) -> Result<Photo> {
        let id = slug(product);
        if id.is_empty() {
            return Err(Error::Invalid("Say which product the photo is for.".into()));
        }
        let shrunk = {
            // The permit travels with the decode, so a cancelled upload can't free it while decoding goes on.
            let permit = self.gate.clone().acquire_owned().await.map_err(|_| Error::Unavailable("photos".into()))?;
            let bytes = upload.to_vec();
            tokio::task::spawn_blocking(move || {
                let out = shrink(&bytes);
                drop(permit);
                out
            })
            .await
            .map_err(|_| Error::Unavailable("photos".into()))??
        };
        let _one_writer = self.writing.lock().await;
        let old = self.get(t, product)?;
        if old.is_none() && self.store.scan(&t.key("photo", ""))?.len() >= MAX_PHOTOS {
            return Err(Error::Invalid(format!("A business can keep up to {MAX_PHOTOS} photos.")));
        }
        // Named by content: a new photo gets a new address, so no phone shows a stale cached copy.
        let hash: String = Sha256::digest(&shrunk.jpeg).iter().take(10).map(|b| format!("{b:02x}")).collect();
        let key = format!("{}/{id}-{hash}.jpg", t.as_str());
        let photo = Photo {
            product: product.trim().into(),
            url: self.blobs.url(&key),
            key: key.clone(),
            bytes: shrunk.jpeg.len(),
            width: shrunk.width,
            height: shrunk.height,
            original_bytes: upload.len(),
        };
        self.blobs.put(&key, shrunk.jpeg, "image/jpeg").await?;
        let record = serde_json::to_vec(&photo).map_err(|e| Error::Storage(e.to_string()))?;
        self.store.write(&[(t.key("photo", &id), Some(record))])?;
        if let Some(old) = old.filter(|o| o.key != key) {
            let _ = self.blobs.delete(&old.key).await; // an orphan file is harmless; a lost record is not
        }
        Ok(photo)
    }

    pub fn get(&self, t: &Tenant, product: &str) -> Result<Option<Photo>> {
        self.store
            .get(&t.key("photo", &slug(product)))?
            .map(|v| serde_json::from_slice(&v).map_err(|e| Error::Storage(e.to_string())))
            .transpose()
    }

    pub fn list(&self, t: &Tenant) -> Result<Vec<Photo>> {
        self.store
            .scan(&t.key("photo", ""))?
            .into_iter()
            .map(|(_, v)| serde_json::from_slice(&v).map_err(|e| Error::Storage(e.to_string())))
            .collect()
    }

    pub async fn delete(&self, t: &Tenant, product: &str) -> Result<()> {
        let _one_writer = self.writing.lock().await;
        let photo = self.get(t, product)?.ok_or_else(|| Error::NotFound(product.into()))?;
        self.store.write(&[(t.key("photo", &slug(product)), None)])?;
        let _ = self.blobs.delete(&photo.key).await;
        Ok(())
    }

    /// Photos of the products a customer asked about, chosen by code from the shop's own rows.
    pub fn for_question(&self, t: &Tenant, question: &str, hits: &[Hit]) -> Result<Vec<Photo>> {
        let mut out = vec![];
        for p in contract::asked_products(question, hits) {
            if let Some(photo) = self.get(t, &p)? {
                out.push(photo);
            }
        }
        out.truncate(3);
        Ok(out)
    }

    /// Bytes of a stored photo, for storage with no public address of its own.
    pub async fn bytes(&self, key: &str) -> Result<Option<Vec<u8>>> {
        self.blobs.get(key).await
    }
}
