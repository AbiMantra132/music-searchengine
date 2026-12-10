import json
import pandas as pd

def inspect_dataset(filepath):
  df = pd.read_csv(filepath)

  print("Jumlah baris & kolom", df.shape)
  print("Nama Kolom", df.columns.tolist())
  print("\nJumlah data kosong per kolom:")
  print(df.isnull().sum())
  print("\n5 baris pertama:")
  print(df.head())


def load_documents(filepath, text_columns, output_path="data/processed/documents.json"):
  # baca file CSV dari kagle
  df = pd.read_csv(filepath)

  # hapus baris yang kosong & duplikat
  df = df.dropna(subset=text_columns).drop_duplicates().reset_index(drop=True)

  # ubah tabel menjadi dictionary dokumen
  documents = []
  for doc_id, row in df.iterrows():
    combined_text = " ".join(str(row[col]) for col in text_columns)

    documents.append({
      "doc_id": doc_id,
      "text": combined_text,
      "metadata": {col: str(row[col]) for col in text_columns}
    })

  with open(output_path, "w", encoding="utf-8") as f:
    json.dump(documents, f, indent=2, ensure_ascii=False)
  
  print(f"Berhasil memuat {len(documents)} dokumen ke {output_path}")
  return documents

