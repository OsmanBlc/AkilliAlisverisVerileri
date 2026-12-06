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

## Docker Desktop ile tüm platformu çalıştırma

Windows'ta Docker Desktop'ı kurup açın ve Docker Engine'in hazır olmasını
bekleyin. Gerekirse WSL 2 backend'ini etkinleştirin. Ardından proje kökünde:

```powershell
Copy-Item .env.example .env
```

`.env` içindeki `POSTGRES_PASSWORD` ve `HOST_API_KEY` değerlerini değiştirin.
Compose bağlantı dizesini oluşturduğu için veritabanı parolası URL-güvenli
karakterlerden oluşmalıdır (harf, rakam, `-` ve `_`). IKWIW widget'ını
kullanacaksanız `IKWIW_API_URL` ve `IKWIW_API_KEY` değerlerini de tanımlayın.

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f storefront
```

Mağaza ve API `http://127.0.0.1:8000/` adresinde, Swagger
`http://127.0.0.1:8000/docs` adresindedir. `APP_PORT` ile mağazanın host
portunu, `POSTGRES_PORT` ile PostgreSQL'in host portunu değiştirebilirsiniz.
Compose içindeki `storefront` servisi başlangıçta migration'ları ve ürün
aktarımı çalıştırır; mevcut FastAPI uygulaması statik frontend'i de sunar.
`host-backend` servisi yalnızca Compose ağı içinde `storefront` tarafından
kullanılır.

PostgreSQL verileri `catalog_postgres_data` named volume'unda kalıcıdır.
`docker compose down` container'ları durdurur ama veriyi korur. Named volume'u
ve veritabanı verilerini silmek için `docker compose down -v` komutunu çalıştırın.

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
gösterilir ve sepete eklenebilir. IKWIW erişilemiyorsa hata yalnızca widget
içinde gösterilir; katalog, arama ve yerel sepet işlemleri çalışmaya devam eder.
Sepet penceresindeki “Sepeti onayla” işlemi,
ürün SKU'su, miktarı ve beklenen birim fiyatını `POST
/api/v1/host-carts/checkout` üzerinden Host Backend'e gönderir. Sepet yalnızca
Host Backend'in onaylı ve aynı içerikli yanıtı doğrulandıktan sonra temizlenir;
başarısız veya zaman aşımına uğrayan aktarım aynı checkout kimliğiyle güvenle
tekrar denenebilir.

Arayüz farklı ekranlara uyum sağlar: masaüstünde ürünler dört, tablette üç
sütunda; mobilde iki sütunda veya dar telefonlarda yatay kartlar hâlinde
gösterilir. Mobil navigasyon açılır menü, sepet alt panel olarak sunulur;
öneri widget'ı küçük ekran genişliğine ve güvenli alan boşluklarına göre
konumlanır.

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

## Demo sunumu

Sunum dosyasını [demo/index.html](./demo/index.html) olarak açın. Ok tuşları,
PageUp/PageDown veya ekrandaki düğmelerle slaytlar arasında ilerleyin; yazdır
menüsünden PDF olarak kaydedebilirsiniz. Akış ana sayfa/katalogtan başlayıp
widget, sepet aktarımı ve fiyat/stok hata senaryolarıyla devam eder. Canlı demo
için önce servisleri, `.env` değerlerini ve IKWIW bağlantısını doğrulayın.

## Proje adımları sorumluluk grafiği

Çubuk uzunluğu kapsanan adım sayısını gösterir:

```text
1–7   Osman   [#######]
8–15  Mustafa [########]
```

## Testler

```powershell
python -m pip install -r requirements-dev.txt
pytest
```

Pytest hem mevcut birim testlerini hem de `tests/test_e2e.py` içindeki katalog,
widget, Host Backend, checkout ve hata senaryolarını çalıştırır. Testler kalıcı
veritabanına bağlanmadan SQLite bellek veritabanı kullanır.

Postman testleri için `postman/akilli-alisveris.postman_collection.json`
koleksiyonunu içe aktarın ve Collection Runner'da istekleri sırasıyla çalıştırın.
Koleksiyon değişkenlerindeki `storefrontBaseUrl` ve `hostBackendBaseUrl`
değerlerini kendi ortamınıza göre düzenleyin. Geçersiz anahtar testi için Host
Backend'de `HOST_API_KEY` tanımlı olmalıdır. Docker Compose Host Backend portunu
host'a açmaz; doğrudan Host Backend istekleri için yerelde `uvicorn
host_backend.main:app --host 127.0.0.1 --port 8001` çalıştırın. Widget testi,
IKWIW yapılandırılmışsa başarılı yanıtı; yapılandırılmamış veya erişilemezse
beklenen 502/503/504 yanıtlarını kabul eder.
