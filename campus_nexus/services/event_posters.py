"""Turns whatever picture staff choose into a poster that is quick to load and safe to publish."""
import io
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_UPLOAD_MB = 15
MAX_PIXELS = 60_000_000
# Large enough to read the small print on a big screen.
LONGEST_SIDE = 1600


def prepare_poster(upload):
    """
    A smaller JPEG of `upload`, the right way up, under a new name.

    Saving the picture again leaves behind what phones hide in it, such as where it was taken.
    """
    if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(f"This picture is larger than {MAX_UPLOAD_MB} MB. Choose a smaller one.")
    upload.seek(0)
    try:
        with Image.open(upload) as picture:
            if picture.width * picture.height > MAX_PIXELS:
                raise ValidationError("This picture has too many pixels. Choose a smaller one.")
            # JPEGs can be read at a reduced size, which keeps memory use low on the server.
            picture.draft("RGB", (LONGEST_SIDE, LONGEST_SIDE))
            picture = ImageOps.exif_transpose(picture)
            picture.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
            if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
                picture = picture.convert("RGBA")
                paper = Image.new("RGBA", picture.size, "white")
                picture = Image.alpha_composite(paper, picture)
            made = io.BytesIO()
            picture.convert("RGB").save(made, "JPEG", quality=86, optimize=True, progressive=True)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValidationError("This picture can't be read. Save it as a JPG or PNG and try again.") from error
    return ContentFile(made.getvalue(), name=f"{uuid.uuid4().hex}.jpg")
