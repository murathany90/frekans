import { existsSync, readFileSync } from "node:fs";

const readme = readFileSync("README.md", "utf8");
const turkish = readFileSync("README.tr.md", "utf8");

function requireText(document, label, required) {
  for (const text of required) {
    if (!document.includes(text)) {
      throw new Error(`${label} missing documentation contract: ${text}`);
    }
  }
}

requireText(readme, "README.md", [
  "# GridFreq",
  "## Why GridFreq?",
  "## Capabilities",
  "## Data sources and coverage",
  "## Scientific methods and limitations",
  "### Sampling, alignment and multi-day spectra",
  "### Data handling and interface",
  "## Architecture",
  "## Quick start",
  "## Reliability and maintenance",
  "## License and data usage",
  "README.tr.md",
  "CONTRIBUTING.md",
  "SECURITY.md",
  "CHANGELOG.md"
]);

requireText(turkish, "README.tr.md", [
  "# GridFreq",
  "## Uygulama Sekmeleri ve Kullanım Akışı",
  "## Grafik Yapısı",
  "## Analiz Laboratuvarı",
  "### Örnekleme, çok günlük spektrum ve sönümleme",
  "### Veri hattı ve arayüz notları",
  "## Otomatik İndirme Süreçleri",
  "### TEİAŞ otomatik güncelleme",
  "### Netztransparenz otomatik güncelleme",
  "## Veri Şeması ve Optimize Dosya Yapısı",
  "## GitHub Actions ve Yayın Akışı",
  "Ana canlı uygulama: https://gridfreq.com/",
  "GitHub Pages custom domain: `gridfreq.com`",
  "www.gridfreq.com",
  "Settings > Pages > Custom domain",
  "Enforce HTTPS",
  "TürkTicaret",
  "DNS doğrulama tokenları",
  "https://murathany90.github.io/frekans/",
  "assets/brand/",
  "site.webmanifest",
  "GridFreq SVG logo",
  "scripts/fetch_teias.py",
  "scripts/fetch_netztransparenz.py",
  "scripts/netztransparenz_client.py",
  "official_zip",
  "OAuth token check",
  "Welch PSD",
  "Spektrogram",
  "RoCoF",
  "Çapraz korelasyon",
  "Koherens ve faz",
  "Osilasyon adayı",
  "manifest-summary.json",
  ".frequency.i16",
  "minute.json",
  "hourly.json",
  "meta.json",
  "Canlı Frekans",
  "GridRadar",
  "frequency-ucte-median-1s",
  "1 saniye kaynak çözünürlüğü",
  "yaklaşık 15 dakika gecikme",
  "son 24 saatlik görünüm",
  "Cloudflare Worker + SQLite Durable Object",
  "24 saatlik döner veri tamponu",
  "60 saniyelik frontend yenileme",
  "Tarihsel/Günlük Kıta Avrupası verisi Netztransparenz",
  "canlı/gecikmeli Kıta Avrupası verisi GridRadar",
  "Veriler yalnızca kişisel, ticari olmayan ve fonlanmamış akademik araştırma amaçlarıyla",
  "Ticari veya profesyonel kullanım için GridRadar"
]);

requireText(readme, "README.md scientific behavior", [
  "one-second samples",
  "23-hour and 25-hour daylight-saving transitions",
  "UTC alignment, same-local-time alignment or a manual offset",
  "Welch PSD",
  "short-time Fourier transform (STFT)",
  "Calendar gaps and missing samples remain visible",
  "envelope regression",
  "logarithmic decrement",
  "damped-sinusoid fit",
  "Matrix Pencil (single mode)",
  "latest-month view",
  "coverage against expected daily seconds",
  "source-year indexes",
  "late-arriving samples",
  "keyboard-operable tab and calendar controls",
  "accessible names",
  "JSON report export",
  "event CSV export",
  "print-to-PDF"
]);

requireText(turkish, "README.tr.md scientific behavior", [
  "saniye başına bir örnek",
  "23 veya 25 saat",
  "UTC - otomatik",
  "Aynı yerel saat",
  "manuel saat farkı",
  "Welch PSD",
  "STFT",
  "zarf regresyonu",
  "logaritmik azalma",
  "sönümlü sinüs uyumu",
  "Matrix Pencil (tek mod)",
  "Son ay görünümü",
  "kaynak-yıl indekslerini",
  "geç ulaşan örnekleri",
  "erişilebilir adları",
  "JSON raporu",
  "olay CSV'si",
  "PDF çıktısı"
]);

for (const image of [
  "docs/screenshots/gridfreq-regional-comparison.webp",
  "docs/screenshots/gridfreq-daily-mobile.webp"
]) {
  if (!existsSync(image)) throw new Error(`Missing optimized README screenshot: ${image}`);
  if (!readme.includes(image) || !turkish.includes(image)) {
    throw new Error(`Both language guides must reference ${image}`);
  }
}

console.log("readme_documentation_static ok");
