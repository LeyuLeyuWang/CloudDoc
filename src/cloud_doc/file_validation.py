import logging
from io import BytesIO

from PIL import Image
from pypdf import PdfReader

from .config import MAX_BYTES
from .errors import Problem

# Parser diagnostics can include bytes from a damaged invoice. Expose only the safe error below.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)


def validate_file(data, mime, declared_size):
    if not data or len(data) > MAX_BYTES or len(data) != declared_size:
        raise Problem(
            "SIZE_MISMATCH", "File size exceeds the limit or differs from the declaration."
        )
    try:
        if mime == "application/pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError
            reader = PdfReader(BytesIO(data), strict=True)
            if reader.is_encrypted or not 1 <= len(reader.pages) <= 5:
                raise ValueError
            for page in reader.pages:
                _ = page.mediabox
        else:
            with Image.open(BytesIO(data)) as image:
                if (
                    Image.MIME.get(image.format) != mime
                    or image.width * image.height > 12_000_000
                    or max(image.size) > 8000
                    or getattr(image, "n_frames", 1) != 1
                ):
                    raise ValueError
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
    except Exception:
        raise Problem(
            "INVALID_FILE", "File is damaged, unsupported, encrypted or exceeds format limits."
        ) from None
