import json
import os
import subprocess
from pathlib import Path

script_path = Path("data/script.json")
script = json.loads(script_path.read_text(encoding="utf-8"))
bucket = os.environ["S3_BUCKET"]
prefix = os.environ.get("PRODUCT_IMAGE_PREFIX", "")
asset_dir = Path("assets/products")
asset_dir.mkdir(parents=True, exist_ok=True)

for section in script.get("sections", []):
    for item in section.get("items", []):
        local_images = []
        for image in item.get("images", []):
            # noimage.jpeg is a repository asset, not an S3 product image.
            if image == "noimage.jpeg" and (Path("assets") / image).exists():
                local_images.append(image)
                continue
            if image.startswith("s3://"):
                source = image
                local = asset_dir / Path(image.split("/", 3)[-1]).name
            else:
                image_key = image.lstrip("/")
                # Neon stores the complete S3 key in assets.s3_key. Do not
                # prepend PRODUCT_IMAGE_PREFIX again (which would produce
                # e.g. gundam/product-images/gundam/product-images/...).
                if image_key.startswith("gundam/") or (
                    prefix and image_key.startswith(prefix.rstrip("/") + "/")
                ):
                    key = image_key
                else:
                    key = f"{prefix.rstrip('/')}/{image_key}" if prefix else image_key
                source = f"s3://{bucket}/{key}"
                local = asset_dir / Path(image_key).name
            subprocess.run(["aws", "s3", "cp", source, str(local), "--only-show-errors"], check=True)
            local_images.append(str(local.relative_to("assets")))
        item["images"] = local_images

script_path.write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
print("downloaded product images")
