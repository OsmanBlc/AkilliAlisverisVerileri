import argparse
import json
import random
from itertools import product
from pathlib import Path

import pandas as pd
from faker import Faker


PRODUCTS = [
    ("Süt", "Süt ve süt ürünleri", "Süt", "1 L", 35, ["süt"], ["vejetaryen", "glutensiz"]),
    ("Laktozsuz Süt", "Süt ve süt ürünleri", "Süt", "1 L", 42, ["süt"], ["glutensiz"]),
    ("Yoğurt", "Süt ve süt ürünleri", "Yoğurt", "1 kg", 58, ["süt"], ["vejetaryen", "glutensiz"]),
    ("Beyaz Peynir", "Süt ve süt ürünleri", "Peynir", "500 g", 115, ["süt"], ["vejetaryen", "glutensiz"]),
    ("Kaşar Peyniri", "Süt ve süt ürünleri", "Peynir", "400 g", 145, ["süt"], ["vejetaryen", "glutensiz"]),
    ("Yumurta", "Temel gıda", "Yumurta", "10 adet", 72, ["yumurta"], ["glutensiz"]),
    ("Tam Buğday Ekmeği", "Fırın", "Ekmek", "500 g", 32, ["gluten"], ["vegan", "vejetaryen"]),
    ("Makarna", "Temel gıda", "Makarna", "500 g", 28, ["gluten"], ["vegan", "vejetaryen"]),
    ("Pirinç", "Temel gıda", "Bakliyat ve tahıl", "1 kg", 64, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Kırmızı Mercimek", "Temel gıda", "Bakliyat ve tahıl", "1 kg", 52, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Nohut", "Temel gıda", "Bakliyat ve tahıl", "1 kg", 58, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Zeytinyağı", "Temel gıda", "Yağ", "1 L", 245, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Ayçiçek Yağı", "Temel gıda", "Yağ", "1 L", 89, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Domates Salçası", "Konserve ve sos", "Sos", "830 g", 48, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Bitter Çikolata", "Atıştırmalık", "Çikolata", "80 g", 46, ["soya"], ["vegan", "vejetaryen"]),
    ("Sütlü Çikolata", "Atıştırmalık", "Çikolata", "80 g", 43, ["süt", "soya"], ["vejetaryen", "glutensiz"]),
    ("Fındıklı Gofret", "Atıştırmalık", "Bisküvi ve gofret", "100 g", 34, ["gluten", "süt", "soya", "fındık"], ["vejetaryen"]),
    ("Yulaf Ezmesi", "Kahvaltılık", "Tahıl", "500 g", 62, ["gluten"], ["vegan", "vejetaryen"]),
    ("Mısır Gevreği", "Kahvaltılık", "Tahıl", "350 g", 74, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Elma", "Meyve ve sebze", "Meyve", "1 kg", 39, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Muz", "Meyve ve sebze", "Meyve", "1 kg", 54, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Domates", "Meyve ve sebze", "Sebze", "1 kg", 49, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Salatalık", "Meyve ve sebze", "Sebze", "1 kg", 36, [], ["vegan", "vejetaryen", "glutensiz"]),
    ("Tavuk Göğsü", "Et ve tavuk", "Tavuk", "1 kg", 189, [], ["glutensiz"]),
    ("Ton Balığı", "Konserve ve sos", "Konserve", "160 g", 68, ["balık"], ["glutensiz"]),
]

BRANDS = [
    "Anadolu Bahçesi",
    "Mavi Harman",
    "Bereket Durağı",
    "Günışığı",
    "Sofra Yolu",
    "Yeşil Hasat",
    "Kent Ambarı",
    "Doğa Sepeti",
]


def build_dataset(count: int, seed: int) -> pd.DataFrame:
    if count < 1:
        raise ValueError("Ürün sayısı en az 1 olmalıdır.")

    random.seed(seed)
    Faker.seed(seed)
    fake = Faker("tr_TR")
    combinations = list(product(BRANDS, PRODUCTS))
    selected = random.sample(combinations, min(count, len(combinations)))
    rows = []

    for brand, item in selected:
        name, category, subcategory, unit, base_price, allergens, diet_labels = item
        price = round(base_price * random.uniform(0.8, 1.25), 2)
        stock = random.randint(0, 250)
        rows.append(
            {
                "product_id": fake.bothify(text="SKU-??-########").upper(),
                "name": name,
                "brand": brand,
                "category": category,
                "subcategory": subcategory,
                "price_tl": price,
                "unit": unit,
                "stock_quantity": stock,
                "in_stock": stock > 0,
                "allergens": allergens,
                "diet_labels": diet_labels,
                "data_source": "synthetic",
            }
        )

    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sentetik Türkçe market ürün verisi üretir.")
    parser.add_argument("--count", type=int, default=100, help="Ürün adedi (varsayılan: 100)")
    parser.add_argument("--seed", type=int, default=42, help="Tekrarlanabilir üretim için seed")
    args = parser.parse_args()

    output_dir = Path(__file__).resolve().parent
    dataframe = build_dataset(args.count, args.seed)
    dataframe.to_json(
        output_dir / "products.json",
        orient="records",
        force_ascii=False,
        indent=2,
    )

    csv_dataframe = dataframe.copy()
    for column in ("allergens", "diet_labels"):
        csv_dataframe[column] = csv_dataframe[column].apply(
            lambda values: json.dumps(values, ensure_ascii=False)
        )
    csv_dataframe.to_csv(output_dir / "products.csv", index=False, encoding="utf-8-sig")
    print(f"{len(dataframe)} ürün products.json ve products.csv dosyalarına yazıldı.")


if __name__ == "__main__":
    main()
