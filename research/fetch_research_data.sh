#!/usr/bin/env bash
# Research-only downloads (not used by the app): TrOCR, layout/DocLayNet/MobileNet, embedding and NLI models.
# Writes to $KARMA_DATA_DIR (default <repo>/../KARMA_DATA) and logs every file in MANIFEST.tsv.
# Every file is logged in MANIFEST.tsv with source URL, licence and SHA-256.
# Excluded on purpose (non-commercial / unverified / regional-language): see ../KARMA_DOCS/reference/DATASETS.md.
set -u
ROOT="${KARMA_DATA_DIR:-${KARMA_DATA:-$(cd "$(dirname "$0")/.." && pwd)/../KARMA_DATA}}"
MAN="$ROOT/MANIFEST.tsv"
mkdir -p "$ROOT"
[ -f "$MAN" ] || printf "path\tlicence\tsha256\tbytes\turl\n" > "$MAN"

get() { # get <relative path> <licence> <url>
  local rel="$1" lic="$2" url="$3" out="$ROOT/$1"
  mkdir -p "$(dirname "$out")"
  if grep -q "^$rel	" "$MAN"; then echo "skip $rel"; return; fi
  echo "get  $rel"
  if curl -fL --retry 5 --retry-delay 5 -C - -o "$out" "$url"; then
    printf "%s\t%s\t%s\t%s\t%s\n" "$rel" "$lic" "$(sha256sum "$out" | cut -d' ' -f1)" "$(stat -c %s "$out")" "$url" >> "$MAN"
  else echo "FAIL $rel <- $url" | tee -a "$ROOT/FAILED.txt"; fi
}
hf() { get "$1" "$2" "https://huggingface.co/$3/resolve/main/$4"; }

# --- Models ---------------------------------------------------------------
# English sentence embeddings for theory retrieval (English-only per user; faster than multilingual).
M=sentence-transformers/all-MiniLM-L6-v2
for f in onnx/model.onnx onnx/model_quint8_avx2.onnx tokenizer.json tokenizer_config.json vocab.txt special_tokens_map.json config.json modules.json 1_Pooling/config.json sentence_bert_config.json; do
  hf "models/all-MiniLM-L6-v2/$f" apache-2.0 $M "$f"; done
# TrOCR base handwritten (weights MIT; fine-tuned on IAM, a non-commercial dataset: pilot benchmark only, D20).
M=microsoft/trocr-base-handwritten
for f in config.json generation_config.json merges.txt model.safetensors preprocessor_config.json special_tokens_map.json tokenizer_config.json vocab.json README.md; do
  hf "models/hwr/trocr-base-handwritten/$f" "mit(weights);IAM-trained" $M "$f"; done
# NLI cross-encoder for support / contradiction / insufficient evidence.
M=cross-encoder/nli-deberta-v3-xsmall
for f in onnx/model.onnx onnx/model_quint8_avx2.onnx tokenizer.json tokenizer_config.json spm.model special_tokens_map.json added_tokens.json config.json; do
  hf "models/nli-deberta-v3-xsmall/$f" apache-2.0 $M "$f"; done
# MobileNetV3 ImageNet backbones (torchvision, BSD-3-Clause code; weights for layout fine-tuning).
get models/mobilenet_v3/mobilenet_v3_small-047dcff4.pth bsd-3-clause https://download.pytorch.org/models/mobilenet_v3_small-047dcff4.pth
get models/mobilenet_v3/mobilenet_v3_large-8738ca79.pth bsd-3-clause https://download.pytorch.org/models/mobilenet_v3_large-8738ca79.pth

# --- Theory: NLI ------------------------------------------------------------
for s in train validation test; do
  hf "datasets/snli/$s.parquet" cc-by-sa-4.0 datasets/stanfordnlp/snli "plain_text/$s-00000-of-00001.parquet"; done

# --- Layout: DocLayNet v1.1 subset: all val + test, and train shards chosen to cover every document type ---
# Train shards are SORTED by doc_category (checked from parquet footer stats, 2026-12-19):
#   0-7 financial, 8-13 scientific, 13-18 tenders/laws, 18-23 manuals, 23-25 patents, 25-28 mixed.
# Shards 0-5 were the first (financial-only, biased) pick; 9,10,11,14,16,20,24 add the other types.
TRAIN_SHARDS="0 1 2 3 4 5 9 10 11 14 16 20 24"
D=datasets/docling-project/DocLayNet-v1.1
hf datasets/doclaynet/README.md cdla-permissive-1.0 $D README.md
for f in $(curl -sL "https://huggingface.co/api/datasets/docling-project/DocLayNet-v1.1" | python -c "import sys,json;print('\n'.join(s['rfilename'] for s in json.load(sys.stdin)['siblings'] if s['rfilename'].startswith('data/') and (not '/train-' in s['rfilename'] or int(s['rfilename'].split('train-')[1][:5]) in {int(x) for x in sys.argv[1].split()})))" "$TRAIN_SHARDS" | tr -d '\r'); do
  hf "datasets/doclaynet/$f" cdla-permissive-1.0 $D "$f"; done
echo "done. manifest: $MAN"
