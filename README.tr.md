<div align="center">

<a href="#kurulum"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/hero.webp" alt="youtube-super-mcp: bir video önce transkriptine, sonra zaman damgalı ana noktalar listesine dönüşüyor" width="100%"></a>

[![Release](https://img.shields.io/github/v/release/yasinkocakdev/youtube-super-mcp?style=flat-square&labelColor=0b0b0c&color=c8ff00)](https://github.com/yasinkocakdev/youtube-super-mcp/releases)
[![PyPI](https://img.shields.io/pypi/v/youtube-super-mcp?style=flat-square&labelColor=0b0b0c&color=c8ff00)](https://pypi.org/project/youtube-super-mcp/)
[![License: MIT](https://img.shields.io/github/license/yasinkocakdev/youtube-super-mcp?style=flat-square&labelColor=0b0b0c&color=c8ff00)](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/LICENSE)
[![CI](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml)

### Bir YouTube bağlantısı yapıştırın. Sorun. Söylendiği saniyeye tıklayın.

Claude'un altyazılı YouTube videolarını okumasını sağlayan ücretsiz, açık kaynak bir eklenti.\
Yanıtlar, bilginin geçtiği saniyeye bağlantı verir. Transkript için API anahtarı gerekmez.

<a href="#kurulum"><img alt="Kurulum" src="https://img.shields.io/badge/Kurulum-c8ff00?style=for-the-badge" height="40"></a> <a href="#is-basinda"><img alt="Nasıl çalışıyor" src="https://img.shields.io/badge/Nas%C4%B1l%20%C3%A7al%C4%B1%C5%9F%C4%B1yor-1b1b1e?style=for-the-badge" height="40"></a> <a href="https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md"><img alt="Ham sayılar" src="https://img.shields.io/badge/Ham%20say%C4%B1lar-1b1b1e?style=for-the-badge" height="40"></a>

<sub>[English](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/README.md) · **Türkçe**</sub>

</div>

## Kurulum

[Claude Code](https://code.claude.com/docs), [uv](https://docs.astral.sh/uv/getting-started/installation/) ve `git` gerekir. Şunları Claude Code'un içinde çalıştırın:

```text
/plugin marketplace add yasinkocakdev/youtube-super-mcp
/plugin install youtube-super-mcp@youtube-super-mcp
```

Sonra bir video yapıştırın:

```text
/yt-summary <url>
```

İlk açılışta gerekenler indirilir, bu yaklaşık 30 saniye sürebilir. `/mcp` ilk seferde sunucuyu başarısız gösterirse Claude Code'u yeniden başlatın.

Claude Code'un kendisi için bir Claude planı ya da API hesabı gerekir.

**Claude Desktop ya da başka bir MCP istemcisi** (dışarıdan araç kullanabilen bir uygulama) mi kullanıyorsunuz? Sunucu `uvx youtube-super-mcp` ile çalışır. [Tüm kurulum seçeneklerine](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/install.md) bakın.

Daha önce kurduysanız [son sürüme güncelleyin](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/install.md#update).

<details>
<summary>Terminalde çalışırken izleyin</summary>
<br>

![Terminal kaydı: eklenti kuruluyor, ardından /yt-summary bir özet yazıyor](https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/demo.gif)

<sub>Bekleme süreleri kesildi. Claude'un markdown yanıtı <code>glow</code> ile gösteriliyor. Video: <a href="https://www.youtube.com/watch?v=zCRKvDyyHmI">"Explaining the Circular Economy and How Society Can Re-think Progress"</a>, Ellen MacArthur Foundation, CC BY.</sub>

</details>

> **Bu proje yeni ve siz denedikçe gelişecek.** macOS ve Linux'ta test ediliyor. Windows'ta resmi olarak test edilmedi. Kendi kanalınızla giriş yapmak (kanal analizi ve yorumlara yanıt) henüz gerçek bir YouTube hesabıyla denenmedi. Bir şey bozulursa [bir issue açın](https://github.com/yasinkocakdev/youtube-super-mcp/issues): her bildirim işe yarıyor.

<a id="is-basinda"></a>

## İş başında

19 dakikalık tek bir kimya dersi hakkında gerçek yanıtlar. **Bir görsele tıklayın, video o saniyede açılsın,** kendiniz kontrol edin. Görsellerdeki yazılar ve bağlantı verilen belgeler İngilizcedir.

### Yanıtı ve söylendiği saniyeyi bulur

<a href="https://www.youtube.com/watch?v=59QDwgguggM&t=1071s"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/showcase-ask.webp" alt="/yt-ask: Nötron hangi yıl keşfedildi ve neyi açıkladı? Yanıt: 1932, izotopların neden var olduğunu açıklıyor. Kanıt 17:51'de, altyazı nötronun 1932'de keşfedildiğini söylüyor." width="100%"></a>

```text
/yt-ask <url> In what year was the neutron discovered, and what did it explain?
```

### Bir sayı tutmadığında fark eder

<a href="https://www.youtube.com/watch?v=59QDwgguggM&t=468s"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/showcase-notes.webp" alt="/yt-notes: derste 1,116 g ile 0,58 g arasında iki kat fark olduğu söyleniyor. Notlar hesabı yapmış: 2 değil, 1,92. 07:48'deki slayta bakın." width="100%"></a>

Derste 1,116 g ile 0,58 g arasında "iki kat" fark olduğu söyleniyor. Notlar 3 koşunun 3'ünde de bunu işaretledi. Yanlış olan sayı da olabilir, altyazı da; bu yüzden slayta bakmanızı söylüyorlar.

### 19 dakikayı 9 kilit noktaya indirir

<a href="https://www.youtube.com/watch?v=59QDwgguggM&t=867s"><img src="https://raw.githubusercontent.com/yasinkocakdev/youtube-super-mcp/main/docs/showcase-summary.webp" alt="/yt-summary: 19 dakikalık bir ders, her biri saniyesiyle videonun zaman çizelgesine yerleştirilmiş 9 ana noktaya dönüşüyor. 17,6 saniye, 3 koşunun ortancası." width="100%"></a>

<details>
<summary>Dokuz noktadan dördünü okuyun</summary>

- [02:30](https://www.youtube.com/watch?v=59QDwgguggM&t=150s) Kimyasal tepkimeler atomları yeniden düzenler; atom yaratmaz, yok etmez. Çekirdek kimyası ayrıca ele alınır.
- [05:40](https://www.youtube.com/watch?v=59QDwgguggM&t=340s) Sabit oranlar yasası: belirli bir bileşikte elementler her zaman aynı orandadır.
- [12:26](https://www.youtube.com/watch?v=59QDwgguggM&t=746s) İki sonuç birleştirilince elektronun kütlesi 9,107 × 10⁻³¹ kg çıkar.
- [14:27](https://www.youtube.com/watch?v=59QDwgguggM&t=867s) Rutherford'un deneyi, atomların büyük ölçüde boşluk olduğunu, ortada küçük, ağır ve pozitif bir çekirdek bulunduğunu gösterdi.

</details>

<sub>Görsellerdeki sorular ve yanıtlar kısaltıldı. Tam halleri <a href="https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark-data/2026-12-23/sessions.json">ham verilerde</a>. Video: "Lesson 9 - Lecture 1 - Atomic Theory - OpenStax", Introduction to Physical Science, CC BY. Görseller çizimdir, videodan alınmış kareler değildir.</sub>

Bununla ilginç bir şey mi buldunuz? [Bir issue açıp paylaşın](https://github.com/yasinkocakdev/youtube-super-mcp/issues): videoyu, sorunuzu ve yanıtı.

## Neler yazabilirsiniz?

`<url>` yerine bir YouTube bağlantısı yazın. 🔑 işareti, ücretsiz bir [YouTube API anahtarı](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/configuration.md#youtube-data-api-key) gerektiğini gösterir.

| | Bunu yazın | Aldığınız |
|---|---|---|
| **Öğrenin** | `/yt-summary <url>` | Ana noktalar ve her bölümün özeti |
| | `/yt-notes <url>` | Ders notları: kavramlar, tanımlar, örnekler |
| | `/yt-ask <url> Yığın nedir?` | Yalnızca videoya dayanan, bağlantılı bir yanıt |
| | `/yt-translate İspanyolca <url>` | Özgün zamanlamayla İspanyolca altyazı dosyası |
| **Uygulayın** | `/yt-steps <url>` | Eğitim videosu, numaralı adımlar halinde |
| | `/yt-code <url>` | Videoda söylenen kod ve komutlar. Tahminler "verify" (doğrulayın) diye işaretlenir. |
| | `/yt-recipe <url>` | Malzemeleri ve adımlarıyla bir tarif kartı |
| **Üretin** | `/yt-shorts <url>` | Kancaları ve kesim listesiyle 3-5 Shorts fikri |
| | `/yt-seo <url>` | Kendi videonuz için: başlıklar, bölümlü bir açıklama ve etiketler |
| | `/yt-thumbnail <url>` | Kendi videonuz için: gerçek anlara dayanan üç kapak görseli fikri |
| | `/yt-comments <url>` 🔑 | Sık sorulan sorular ve yanıt taslakları. Hiçbir şey gönderilmez. |
| **Kontrol edin** | `/yt-sponsors <url>` | Sponsorlu kısımların başladığı ve bittiği yerler |
| | `/yt-products <url>` | Adı geçen ürünler ve markalar |

Bu komutlar Claude Code eklentisiyle gelir. Diğer MCP istemcilerinde aynı 13 iş akışı [MCP prompt'u](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/tools.md#skills-and-slash-commands) olarak vardır.

Doğrudan da isteyebilirsiniz: `Bu videoları dizinle, sonra enflasyondan nerede söz ettiklerini bul: <url> <url>`

Yanıtlar hangi dilde yazıyorsanız o dilde gelir. Başka bir dil için sona ekleyin: `/yt-summary <url> İspanyolca`.

**Bir zaman bağlantısını açmak için** macOS'ta Cmd+tık, Windows ve Linux'ta Ctrl+tık kullanın. Bazı terminallerde Option/Alt+tık gerekir. Ya da Claude'a yazmanız yeter: `20:40'ı aç`.

## Neden bu eklenti

- **Kendi bilgisayarınızda çalışır.** Hesap yok, barındırılan bir servis yok. Sunucu hiçbir zaman bir dil modeli çağırmaz; düşünme işini sizin Claude'unuz yapar.
- **Metnin nereden geldiğini gösterir.** Elle yazılmış altyazı, otomatik altyazı ya da çeviri: her transkript etiketlidir.
- **Hatırlar.** Bir transkripti ikinci kez açtığınızda yerel önbellekten birkaç milisaniyede gelir.
- **Videolar arasında arar.** Birkaç videoyu dizinleyip hepsinde birden arama yapın.
- **Kendi dosyalarınızda da çalışır.** Yerel ses ve video için isteğe bağlı Whisper konuşma tanıma.

## Sayılar

19 dakikalık bir dersin tek özeti, 3 koşunun ortancası:

| | 0.1.2 | 0.2.0 |
|---|---:|---:|
| Süre | 23,0 sn | **17,6 sn** |
| Araç çağrısı | 13 | **3** |
| API fiyatlarıyla maliyet | 0,130 $ | **0,102 $** |

İkinci bir Claude oturumu, ilk puanları görmeden 0.2.0 yanıtlarının tamamını kontrol etti: **180 bağlantının 174'ü** ve **330 ifadenin 325'i** doğruydu. Bu küçük bir test: 1 video, komut başına 3 koşu; testi de puanlamayı da bir insan değil, Claude yaptı. Claude planında bu maliyet ek bir fatura değildir. Aralıklar, hatalar ve ham veriler [performans raporunda](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md).

## Neyi yanlış yaptım

| Hatam | Ne yaptım |
|---|---|
| Herkes için yapılmış bir araçta komutlara Türkçe adlar verdim. | 0.2.0'dan beri adlar İngilizce. |
| Bir özet, arama aracını 15 kez çağırdı. Geçen yüzlerce test bunu göstermedi, bir kez kullanmak gösterdi. | Claude artık zamanları transkriptten okuyor. 22 dakikalık aynı videoda 18 araç çağrısı 3'e indi. |
| Kısa videolarda her ana nokta aynı saniyeye bağlanıyordu. | Her nokta için bir arama. Bu, bağlantıları düzeltti ama yukarıdaki 15 aramaya yol açtı. |
| Reddedilen bir çeviri IP engeli sayılıyor, her şey 10 dakika duruyordu. | Artık ayrı bir hata ve hiçbir şeyi durdurmuyor. |
| Bir akşamda yaklaşık 90 istek gönderdim ve YouTube IP adresimi bir süre engelledi. | Bir [istek bütçesi uyarısı](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/limits.md#rate-limits-and-request-budget) ekledim. Engel yine de yaşanabilir. |

Başka bir şey mi buldunuz? [Bir issue açın](https://github.com/yasinkocakdev/youtube-super-mcp/issues).

## Dürüst sınırlar

- Videonun altyazısı olmalı. Altyazı yoksa dosyanın kendisi ve Whisper gerekir.
- Transkriptler YouTube'un **resmi olmayan** bir uç noktasından gelir. Değişebilir ya da çok fazla istek gönderirseniz sizi engelleyebilir.
- Bölümler, yorumlar ve kanal verileri için ücretsiz bir API anahtarı gerekir.
- Konuşmacı adları yoktur.

[Tam listede](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/limits.md#honest-limits) başka araçların nerede daha iyi olduğu da yazıyor.

## Belgeler

- [Kurulum](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/install.md): Claude Desktop, diğer istemciler, ekstralar, kaynaktan kurulum
- [Araçlar ve komutlar](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/tools.md): 21 aracın tamamı, 13 komut ve MCP prompt'ları
- [Yapılandırma](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/configuration.md): API anahtarı, ortam değişkenleri, kendi kanalınız
- [Sınırlar](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/limits.md): Altyazısız videolar, hız sınırları, eksikler
- [Mimari](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/architecture.md): İçeride nasıl çalıştığı
- [Performans](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/performance-report.md) · [Kıyaslama](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/benchmark.md): Ölçümler ve ham veriler
- [Katkı](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CONTRIBUTING.md) · [Güvenlik](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/SECURITY.md) · [Değişiklik günlüğü](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/CHANGELOG.md): Katkı verecekler için

## Kendi kanalınız (OAuth)

İsteğe bağlıdır, yalnızca kendi kanalınızın analizleri ve yorum yanıtları içindir. Kurulumu [Yapılandırma](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/docs/configuration.md#your-own-channel-oauth) sayfasında. Bir yanıtı göndermek için ikinci, onaylı bir çağrı gerekir.

## Hukuk ve etik

- DRM'yi ya da erişim kısıtlamalarını aşmak yoktur. Özel, yaş kısıtlamalı ya da ücretli içerik yoktur.
- Medya indirme **varsayılan olarak kapalıdır** ve YouTube Hizmet Şartları'nı ihlal edebilir. Yalnızca size ait olan ya da indirme izniniz olan içerik için açın.
- Çıktılar kişisel kullanımınız ve incelemeniz içindir. Transkriptleri yeniden yayımlamayın.
- Toplu yanıt yok, spam yok. Nasıl kullandığınızdan siz sorumlusunuz.

## Lisans

[MIT](https://github.com/yasinkocakdev/youtube-super-mcp/blob/main/LICENSE). Kullanmak, değiştirmek ve paylaşmak serbest.

[![Glama'da youtube-super-mcp](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp/badge)](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp)
