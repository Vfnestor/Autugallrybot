import hashlib
import io
import logging

import imagehash

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import Config


logger = logging.getLogger(__name__)


class ImageService:

    @staticmethod
    def max_file_size():

        return Config.MAX_FILE_SIZE_MB * 1024 * 1024

    @staticmethod
    def validate_size(file_size):

        if not file_size:
            raise ValueError("اندازه فایل مشخص نیست.")

        if file_size > ImageService.max_file_size():
            raise ValueError(
                f"حجم عکس نباید بیشتر از {Config.MAX_FILE_SIZE_MB} مگابایت باشد."
            )

    @staticmethod
    def analyze_image(image_bytes):

        try:

            raw_hash = hashlib.sha256(
                image_bytes
            ).hexdigest()

            with Image.open(
                io.BytesIO(image_bytes)
            ) as original:

                if original.format not in (
                    "JPEG",
                    "PNG",
                    "WEBP"
                ):

                    raise ValueError(
                        "فرمت عکس باید JPEG، PNG یا WEBP باشد."
                    )

                if original.width < 300 or original.height < 300:

                    raise ValueError(
                        "ابعاد عکس باید حداقل ۳۰۰ در ۳۰۰ پیکسل باشد."
                    )

                if original.width * original.height > 40000000:

                    raise ValueError(
                        "ابعاد تصویر بیش از حد مجاز است."
                    )

                image = ImageOps.exif_transpose(
                    original
                ).convert("RGB")

                perceptual_hash = str(
                    imagehash.phash(image)
                )

            return {
                "sha256": raw_hash,
                "perceptual_hash": perceptual_hash,
                "width": image.width,
                "height": image.height,
                "format": original.format
            }

        except UnidentifiedImageError:

            raise ValueError(
                "فایل ارسال‌شده یک تصویر معتبر نیست."
            )

        except OSError:

            raise ValueError(
                "خواندن تصویر با مشکل مواجه شد."
            )

    @staticmethod
    def is_similar(hash_one, hash_two, threshold=4):

        if not hash_one or not hash_two:
            return False

        try:

            first = imagehash.hex_to_hash(hash_one)

            second = imagehash.hex_to_hash(hash_two)

            return (
                first - second
            ) <= threshold

        except Exception:

            logger.exception(
                "Perceptual hash comparison failed"
            )

            return False