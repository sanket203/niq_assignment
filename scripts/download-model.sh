#!/bin/sh
# Download SSD MobileNet v2 (COCO) for TensorFlow Serving and verify its checksum.
#
#   sh scripts/download-model.sh MODEL_DIR [MODEL_NAME]
#
# Writes MODEL_DIR/MODEL_NAME/1/saved_model.pb (the layout TF Serving expects) and does nothing if it
# is already there. Used by the `model` service in compose.yaml; can also be run by hand.
#
# download.tensorflow.org has no valid HTTPS certificate, so the archive is fetched over HTTPS from
# the Cloud Storage bucket behind it; the SHA-256 check guards against a corrupted or altered file.
set -eu

MODEL_DIR=${1:?usage: download-model.sh MODEL_DIR [MODEL_NAME]}
MODEL_NAME=${2:-ssd_mobilenet_v2}
URL=https://storage.googleapis.com/download.tensorflow.org/models/object_detection/ssd_mobilenet_v2_coco_2018_03_29.tar.gz
SHA256=b9380178b2e35333f1a735e39745928488bdabeb9ed20bc6fa07af8172cb5adc
ARCHIVE_ROOT=ssd_mobilenet_v2_coco_2018_03_29

target="$MODEL_DIR/$MODEL_NAME/1/saved_model.pb"
if [ -f "$target" ]; then
    echo "Model already present: $target"
    exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

echo "Downloading $URL"
curl -fL --retry 3 -o "$work/model.tar.gz" "$URL"

if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$work/model.tar.gz" | cut -d ' ' -f 1)
else
    actual=$(shasum -a 256 "$work/model.tar.gz" | cut -d ' ' -f 1)  # macOS
fi
if [ "$actual" != "$SHA256" ]; then
    echo "Checksum mismatch for the model archive: expected $SHA256, got $actual" >&2
    exit 1
fi

tar -xzf "$work/model.tar.gz" -C "$work"
mkdir -p "$MODEL_DIR/$MODEL_NAME/1"
mv "$work/$ARCHIVE_ROOT/saved_model/saved_model.pb" "$target"
chmod -R a+rX "$MODEL_DIR"
echo "Model ready: $target"
