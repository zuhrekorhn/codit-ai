// Eklenen görseli yüklenmeden önce tarayıcıda hazırlar. Model büyük görseli zaten küçültüyor, küçük
// dosya ise daha çabuk yüklenir.

export const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];

// Sunucunun kabul ettiği en büyük dosya (contracts/openapi/media-jobs.yaml, uploadFile).
const MAX_BYTES = 5 * 1024 * 1024;
const MAX_SIDE = 2048;
const JPEG_QUALITY = 0.9;

// Mesajı sözleşmedeki hata kodudur.
export class ImageError extends Error {}

export async function shrinkImage(file: Blob): Promise<Blob> {
  if (!IMAGE_TYPES.includes(file.type)) throw new ImageError("unsupported_file_type");
  const picture = await createImageBitmap(file).catch(() => {
    throw new ImageError("unreadable_image");
  });
  try {
    const scale = Math.min(1, MAX_SIDE / Math.max(picture.width, picture.height));
    // Telefon fotoğrafının yönü dosyanın içinde ayrı bir bilgidir ve sunucu onu konumla birlikte
    // siler. Fotoğraf yan durmasın diye JPEG hep yeniden çizilir.
    const isReady = scale === 1 && file.size <= MAX_BYTES && file.type !== "image/jpeg";
    if (isReady) return file;
    // Ekran görüntüsündeki yazı JPEG'de bozulur, PNG sığdığı sürece PNG kalır.
    const png = file.type === "image/png" ? await draw(picture, scale, "image/png") : null;
    if (png && png.size <= MAX_BYTES) return png;
    return await draw(picture, scale, "image/jpeg");
  } finally {
    picture.close();
  }
}

async function draw(picture: ImageBitmap, scale: number, type: "image/png" | "image/jpeg") {
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new ImageError("unreadable_image");
  if (type === "image/jpeg") {
    // JPEG'de saydamlık yok, boyanmasaydı saydam yerler siyah olurdu.
    context.fillStyle = "white";
    context.fillRect(0, 0, canvas.width, canvas.height);
  }
  context.imageSmoothingQuality = "high";
  context.drawImage(picture, 0, 0, canvas.width, canvas.height);
  const drawn = await new Promise<Blob | null>((resolve) =>
    canvas.toBlob(resolve, type, JPEG_QUALITY),
  );
  if (!drawn) throw new ImageError("unreadable_image");
  return drawn;
}
