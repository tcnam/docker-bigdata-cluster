#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: download_runtimes.sh [OPTIONS]

Pre-download Java 17 and Java 8 (Eclipse Temurin) Linux tarballs into
docker/images/files/ for offline linking via mise during Docker builds.

Options:
  --arch <arm64|amd64>       Target Linux architecture (default: $IMAGE_ARCH or host arch)
  --java-17 <version>        Java 17 tag/version (default: $JAVA_17_VERSION or temurin-17)
  --java-8 <version>         Java 8 tag/version (default: $JAVA_8_VERSION or temurin-8)
  --output-dir <path>        Destination directory (default: ./docker/images/files)
  --force                    Re-download archives even if they already exist
  -h, --help                 Show this help message
EOF
}

detect_arch() {
  case "$(uname -m)" in
    arm64|aarch64) echo "arm64" ;;
    x86_64|amd64)  echo "amd64" ;;
    *)
      echo "ERROR: Unsupported host architecture '$(uname -m)'; specify --arch arm64|amd64" >&2
      exit 1
      ;;
  esac
}

extract_java_major() {
  local ver="$1"
  if [[ "$ver" =~ ([0-9]+) ]]; then
    echo "${BASH_REMATCH[1]}"
  else
    echo "ERROR: Could not extract major Java version from '${ver}'" >&2
    exit 1
  fi
}

ARCH="${IMAGE_ARCH:-$(detect_arch)}"
JAVA_17_VERSION="${JAVA_17_VERSION:-temurin-17}"
JAVA_8_VERSION="${JAVA_8_VERSION:-temurin-8}"
OUTPUT_DIR="./docker/images/files"
FORCE=false

while [ $# -gt 0 ]; do
  case "$1" in
    --arch)
      ARCH="$2"
      shift 2
      ;;
    --java-17)
      JAVA_17_VERSION="$2"
      shift 2
      ;;
    --java-8)
      JAVA_8_VERSION="$2"
      shift 2
      ;;
    --output-dir)
      OUTPUT_DIR="$2"
      shift 2
      ;;
    --force)
      FORCE=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

case "${ARCH}" in
  arm64) ADOPTIUM_ARCH="aarch64" ;;
  amd64) ADOPTIUM_ARCH="x64" ;;
  *)
    echo "ERROR: Unsupported --arch '${ARCH}' (expected 'arm64' or 'amd64')" >&2
    exit 1
    ;;
esac

mkdir -p "${OUTPUT_DIR}"

download_if_needed() {
  local label="$1"
  local url="$2"
  local dest="$3"

  if [ "${FORCE}" = true ] || [ ! -f "${dest}" ]; then
    echo "Downloading ${label} -> ${dest}"
    curl -fSL "${url}" -o "${dest}.tmp"
    mv "${dest}.tmp" "${dest}"
  else
    echo "Already exists (use --force to re-download): ${dest}"
  fi
}

JAVA_17_MAJOR="$(extract_java_major "${JAVA_17_VERSION}")"
JAVA_8_MAJOR="$(extract_java_major "${JAVA_8_VERSION}")"

JAVA_17_FILE="${OUTPUT_DIR}/java-${JAVA_17_VERSION}-linux-${ARCH}.tar.gz"
JAVA_8_FILE="${OUTPUT_DIR}/java-${JAVA_8_VERSION}-linux-${ARCH}.tar.gz"

download_if_needed \
  "Java ${JAVA_17_MAJOR} (${JAVA_17_VERSION}, linux/${ADOPTIUM_ARCH})" \
  "https://api.adoptium.net/v3/binary/latest/${JAVA_17_MAJOR}/ga/linux/${ADOPTIUM_ARCH}/jdk/hotspot/normal/eclipse" \
  "${JAVA_17_FILE}"

download_if_needed \
  "Java ${JAVA_8_MAJOR} (${JAVA_8_VERSION}, linux/${ADOPTIUM_ARCH})" \
  "https://api.adoptium.net/v3/binary/latest/${JAVA_8_MAJOR}/ga/linux/${ADOPTIUM_ARCH}/jdk/hotspot/normal/eclipse" \
  "${JAVA_8_FILE}"

ls -lh "${JAVA_17_FILE}" "${JAVA_8_FILE}"
