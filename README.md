# Katalog veritabanı (Adım 2)

Ürün kataloğu PostgreSQL, SQLAlchemy 2 ve Alembic ile yönetilir. Ürün kimliği
üretici verisindeki `product_id`/SKU değeridir. Markalar, hiyerarşik kategoriler,
alerjenler ve diyet etiketleri normalize edilmiştir; fiyat ve stok değişimleri
zaman damgalı kayıtlar olarak saklanır.

## PostgreSQL'i başlatma

1. `.env.example` dosyasını `.env` olarak kopyalayın.
2. `POSTGRES_PASSWORD` için güçlü bir yerel parola belirleyin ve aynı parolayı
   `DATABASE_URL` içindeki kullanıcı/parola bölümüne URL-encode ederek yazın.
3. `docker compose up -d db` komutuyla PostgreSQL 16'yı başlatın (varsayılan
   host portu 5433'tür; 5432'deki mevcut PostgreSQL kurulumuyla çakışmaz).

`.env` gizli bilgileri içerir ve Git tarafından yok sayılır. Örnek dosyayı
üretim ortamında kullanmayın.

## Şema ve sentetik ürünleri yükleme

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m app.import_products
```

Ürün aktarımı `products.json` dosyasını kullanır. Aynı dosyanın tekrar
aktarılması yeni ürün/marka/kategori/etiket çoğaltmaz; yalnızca değişen fiyat ve
stok için yeni geçmiş kaydı ekler.

## Katalog API'si

```powershell
uvicorn app.main:app --reload
```

Mağaza arayüzü `http://127.0.0.1:8000/`, Swagger arayüzü
`http://127.0.0.1:8000/docs` adresindedir. Ürün arama, listeleme, detay, fiyat,
stok, kategori ve aynı kategorideki alternatifler `/api/v1` altında sunulur.
Arayüzde arama ve kategori filtreleri bu API'yi kullanır; sepet miktarları ve
ara toplam tarayıcının `localStorage` alanında saklanır. Ana sayfa ve ürün
listeleme alanında sağ alttaki “İyi öneriler” düğmesi IKWIW öneri widget'ını
açar. Widget, `POST /api/v1/widget/query` üzerinden öneri servisine bağlanır;
ürün SKU/adı ile eşleşen öneriler mağaza kataloğundaki ürün kartlarıyla
gösterilir ve sepete eklenebilir. Sepet penceresindeki “Sepeti onayla” işlemi,
ürün SKU'su, miktarı ve beklenen birim fiyatını `POST
/api/v1/host-carts/checkout` üzerinden Host Backend'e gönderir. Sepet yalnızca
Host Backend'in onaylı ve aynı içerikli yanıtı doğrulandıktan sonra temizlenir;
başarısız veya zaman aşımına uğrayan aktarım aynı checkout kimliğiyle güvenle
tekrar denenebilir.

## Host backend (IKWIW widget proxy)

`host_backend.main:app` servisini `uvicorn host_backend.main:app --port 8001`
komutuyla başlatın. Varsayılan widget endpoint'i `POST /widget/query` olup
`X-API-Key` başlığını ve JSON gövdeyi bekler; istek, `IKWIW_API_URL` adresine
`Authorization: Bearer ...` ile gönderilir. IKWIW yanıtının gövdesi ve HTTP
durum kodu widget'a iletilir. Mağaza API'si host backend'e sunucu tarafından
bağlanır ve `HOST_API_KEY` değerini tarayıcıya göndermez. `.env` içinde
`HOST_API_KEY`, `HOST_BACKEND_URL` (varsayılan `http://127.0.0.1:8001`),
`IKWIW_API_URL` ve `IKWIW_API_KEY` değerlerini tanımlayın; gerekiyorsa
`WIDGET_ALLOWED_ORIGINS` değerini de ayarlayın. İki servisi ayrı terminallerde
çalıştırın. Endpoint/yetkilendirme biçimi varsayımdır; gerçek IKWIW entegrasyon
ayrıntıları geldiğinde bu ayarlar ve endpoint güncellenmelidir.

## Host sepet API'si

Host backend aynı PostgreSQL kataloğunu kullanır:

- `POST /api/v1/carts` sepet oluşturur.
- `GET /api/v1/carts/{id}` sepeti görüntüler.
- `POST /api/v1/carts/{id}/items` ürünü sepete ekler.
- `DELETE /api/v1/carts/{id}/items/{sku}` ürünü çıkarır.
- `POST /api/v1/carts/{id}/confirm` sepeti onaylar.
- `POST /api/v1/carts/checkout` sepeti tek transaction'da oluşturup onaylar;
  `checkout_id` aynı içerikle tekrar gönderilirse önceki onay yanıtı döner.

Fiyat ve stok geçmişi her işlemde kontrol edilir; onay sırasında sepet, ürün ve
güncel stok satırları PostgreSQL transaction/row lock ile korunur. Fiyat veya
stok değişmişse onay 409 döner ve stok güncellemesi yapılmaz. Checkout isteği
mağazada görülen birim fiyatları da gönderir; fiyat değişmişse sepet
onaylanmadan reddedilir. Kullanıcıya onay numarası ve ürün/miktar/toplam
makbuzu gösterilir. Fiyat ve stok çakışmaları güncel bilgilerle bildirilir;
geçici backend/bağlantı hatalarında sepet korunur ve aynı anahtarla yeniden
deneme sunulur.

Migration oluşturmak için:

```powershell
alembic revision --autogenerate -m "describe catalog change"
```

## Testler

```powershell
python -m unittest discover -s tests
```
