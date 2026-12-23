<div align="center">

# youtube-super-mcp

[![CI](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/yasinkocakdev/youtube-super-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/yasinkocakdev/youtube-super-mcp)](LICENSE)
[![Release](https://img.shields.io/github/v/release/yasinkocakdev/youtube-super-mcp)](https://github.com/yasinkocakdev/youtube-super-mcp/releases)
[![PyPI](https://img.shields.io/pypi/v/youtube-super-mcp)](https://pypi.org/project/youtube-super-mcp/)

Altyazısı olan her YouTube videosunu Claude'a zaman damgalı, aranabilir ve önbellekli bir transcript olarak verir.\
Özet, çeviri, soru-cevap ve notları 13 skill ile kendi Claude'unuz yapar; sunucu hiçbir zaman LLM çağırmaz.\
Yerel, ücretsiz ve MIT lisanslı: hesap gerekmez, transcript için API anahtarı da gerekmez.

![Demo: eklentiyi kur, ardından /yt-summary bir YouTube videosunun İngilizce özetini yazar](docs/demo.gif)

<sub>Demo: eklenti kurulumu, ardından <code>/yt-summary</code> ile İngilizce özet (Claude'un markdown yanıtı <code>glow</code> ile gösteriliyor; Claude'u bekleme süresi kesildi). Video: Ellen MacArthur Foundation, <a href="https://www.youtube.com/watch?v=zCRKvDyyHmI">"Explaining the Circular Economy and How Society Can Re-think Progress"</a>, CC BY.</sub>

[English](README.md)

</div>

## İçindekiler

- [Hızlı başlangıç (Claude Code eklentisi)](#hızlı-başlangıç-claude-code-eklentisi)
- [Bununla ne yapabilirsiniz?](#bununla-ne-yapabilirsiniz)
- [Örnek](#örnek)
- [Mimari](#mimari)
- [Araçlar (21)](#araçlar-21)
- [Skill'ler ve slash komutları](#skilller-ve-slash-komutları)
- [Yapılandırma](#yapılandırma)
- [YouTube Data API anahtarı](#youtube-data-api-anahtarı)
- [Kendi kanalınız (OAuth)](#kendi-kanalınız-oauth)
- [Altyazısız videolar](#altyazısız-videolar)
- [Hız sınırları ve istek bütçesi](#hız-sınırları-ve-istek-bütçesi)
- [Hukuk ve etik](#hukuk-ve-etik)
- [Neyi yanlış yaptım, nasıl düzelttim](#neyi-yanlış-yaptım-nasıl-düzelttim)
- [Dürüst sınırlar](#dürüst-sınırlar)
- [Glama kaydı](#glama-kaydı)
- [Geliştirme](#geliştirme)
- [Lisans](#lisans)

Farkı nedir:

- **Yerel ve ücretsiz.** Kendi makinenizde çalışır. Hesap yok, barındırılan servis yok, LLM maliyeti yok. Transkriptler için API anahtarı gerekmez.
- **Her transkriptin kaynağı etiketlidir.** Her sonuç metnin nereden geldiğini söyler: `manual`, `auto`, `asr-local` veya çeviri (`kind`, `is_translation`, `source`).
- **Metnin üstünde yapı.** Segment id'leri, sayfalama, `&t=` bağlantıları, arama ve parçalama. Kıyaslamamızda (2026-12-17, 3 test videosu) transkript metni ücretsiz `youtube-transcript-api` CLI ile aynıydı (1704/1704, 385/385, 24/24 segment) ve kontrol edilen 159 `&t=` bağlantısının hepsi doğru saniyeye gitti.
- **Önbellekteyken hızlı.** Önbellekteki bir transkript sayfası 3-9 ms sürer. Soğuk çekim yaklaşık 1,1-1,3 sn sürdü.
- **Türkçeye uygun arama.** Aksansız yazılmış 10 test sorgusunun 10'u bulundu (diyakritik katlama).
- **Yerel konuşma tanıma.** Whisper kendi makinenizde, 100 dil, Apple Silicon'da gerçek zamanın 30-140 katı hızında (mlx-whisper ile ölçüldü).

Sayılar [docs/benchmark.md](docs/benchmark.md) dosyasından gelir. 
> [!NOTE]
> Örneklem küçüktür; kesin sıralama değil, büyüklük mertebesi olarak okuyun.

**0.1.2'ye karşı 0.2.0:** 19 dakikalık bir videonun tek özeti, 3 koşunun ortancası.

| | 0.1.2 | 0.2.0 |
|---|---|---|
| Süre | 23,0 sn | 17,6 sn |
| Araç çağrısı | 13 | 3 |
| Önbellekten gelmeyen girdi token'ı | 21.675 | 16.787 |
| Çıktı token'ı | 3.506 | 2.584 |
| API karşılığı maliyet (Claude planında ek fatura değildir) | 0,130 $ | 0,102 $ |

Aralıklar, doğruluk, sınırlar ve ham veri: [performans raporu](docs/performance-report.md) (İngilizce).

## Hızlı başlangıç (Claude Code eklentisi)

[uv](https://docs.astral.sh/uv/getting-started/installation/) (Python'u sizin için indirir) ve `git` gerekir.

Şu iki komutu Claude Code'un içinde çalıştırın:

```text
/plugin marketplace add yasinkocakdev/youtube-super-mcp
/plugin install youtube-super-mcp@youtube-super-mcp
```

Ya da terminaldeki karşılıklarını çalıştırın:

```bash
claude plugin marketplace add yasinkocakdev/youtube-super-mcp
claude plugin install youtube-super-mcp@youtube-super-mcp
```

Eklenti varsayılan olarak kullanıcınız için (tüm projeler) kurulur. Sunucuyu `uv run --no-dev --frozen --project ${CLAUDE_PLUGIN_ROOT} youtube-super-mcp` ile başlatır.

> [!NOTE]
> İlk açılışta bağımlılıklar indirilir ve yaklaşık 30 saniyeye kadar sürebilir. Sunucu durumunu görmek için Claude Code içinde `/mcp` yazın. İlk açılışta başarısız görünürse Claude Code'u yeniden başlatın.

Claude Code araç adlarını şöyle gösterir. Eklenti kurulumu: `mcp__plugin_youtube-super-mcp_youtube-super-mcp__<tool>`. Düz MCP kurulumu: `mcp__youtube-super-mcp__<tool>`. Bu adlar `--allowedTools` ve izinler için gerekir.

Sonra deneyin:

```text
/yt-summary https://www.youtube.com/watch?v=VIDEO_ID
```

### Diğer kurulum seçenekleri

Eklenti olmadan Claude Code:

```bash
claude mcp add youtube-super-mcp -- uvx youtube-super-mcp
```

Claude Desktop ve diğer MCP istemcileri (stdio). Bunu `claude_desktop_config.json` dosyasına ekleyin. macOS'ta dosya `~/Library/Application Support/Claude/claude_desktop_config.json` yolundadır. Windows'ta `%APPDATA%\Claude\claude_desktop_config.json` yolundadır. Düzenledikten sonra Claude Desktop'u yeniden başlatın.

```json
{
  "mcpServers": {
    "youtube-super-mcp": {
      "command": "uvx",
      "args": ["youtube-super-mcp"],
      "env": { "YOUTUBE_API_KEY": "optional-your-key" }
    }
  }
}
```

İsteğe bağlı ekstralarla:

```bash
uvx --from "youtube-super-mcp[asr,vision]" youtube-super-mcp
```

> [!TIP]
> PyPI paketi yayımlanmış sürümdür. Henüz yayımlanmamış en güncel kodu çalıştırmak için `uvx --from git+https://github.com/yasinkocakdev/youtube-super-mcp youtube-super-mcp` kullanın.

Kaynaktan (geliştirme):

```bash
git clone https://github.com/yasinkocakdev/youtube-super-mcp
cd youtube-super-mcp
uv sync
bash scripts/check.sh
```

### Gereksinimler

- Python 3.12 veya üstü ve [uv](https://docs.astral.sh/uv/).
- `ffmpeg` ve `ffprobe`: yalnızca yerel medya araçları için (`transcribe_local`, `extract_frames`, `cut_clips`). Altyazıyı kliplere gömmek için libass destekli bir ffmpeg gerekir.
- İsteğe bağlı ekstralar: `asr` (Whisper: Apple Silicon'da mlx-whisper, diğerlerinde faster-whisper), `vision` (`extract_frames` için OCR), `download` (yt-dlp).

## Bununla ne yapabilirsiniz?

Daha önce hiç MCP aracı kullanmadınız mı? Eklentiyi kurun, Claude Code'u açın, bir satırı kopyalayın ve `<url>` yerine YouTube bağlantısını yazın. 🔑 işareti, ücretsiz bir [YouTube API anahtarı](#youtube-data-api-anahtarı) gerektiğini gösterir; diğerleri anahtarsız çalışır.

| Siz | Bunu yazın | Sonuç |
|---|---|---|
| **Öğrenci** | `/yt-notes <url>` | Ders notu: kavramlar, tanımlar, örnekler ve özet maddeler. |
| | `/yt-ask <url> Yığın ile kuyruk arasındaki fark ne?` | Yalnızca videoya dayanan bir yanıt ve ilgili anların bağlantıları. |
| | `/yt-summary <url>` | Ana noktalar ve bölüm bölüm özet. |
| **Yazılımcı** | `/yt-steps <url>` | Eğitim videosunun ön koşulları, araçları ve numaralı adımları. |
| | `/yt-code <url>` | Videoda söylenen kod ve komutlar. Konuşmadan çıkarılan kod "doğrulayın" diye işaretlenir. |
| **İçerik üreticisi** | `/yt-shorts <url>` | Kanca, altyazı ve kesim listesiyle 3-5 Shorts fikri. |
| | `/yt-seo <url>` | Kendi videonuz için başlıklar, bölümlü açıklama, etiketler ve hashtag'ler. |
| | `/yt-comments <url>` 🔑 | Temalar, sık sorulan sorular ve yanıt taslakları. Hiçbir şey gönderilmez. |
| **Araştırmacı** | `Bu videoları dizinle, sonra enflasyondan nerede söz ettiklerini bul: <url> <url>` | Bütün videolardan eşleşen anlar, bağlantılarıyla. |
| | `/yt-sponsors <url>` | Sponsor bölümleri ve kendi tanıtımları, başlangıç ve bitiş bağlantılarıyla. |
| | `@handle kanalının son 20 videosunu listele` 🔑 | Kanalın en son yüklemeleri. |
| **Dil öğrenen** | `/yt-translate İspanyolca <url>` | Özgün zamanlamayla İspanyolca altyazı dosyası (SRT). |
| | `/yt-ask <url> "by the way" nerede geçiyor?` | İfadenin söylendiği anlar; açıp dinleyebilirsiniz. |

**Dil.** Yanıtlar, yazdığınız dilde gelir. Başka bir dil için sona ekleyin: `/yt-summary <url> İspanyolca`.

**Zaman bağlantılarını açma.** macOS'ta Cmd+tık, Windows ve Linux'ta Ctrl+tık. Bazı terminallerde Option/Alt+tık. Ya da Claude'a yazın: `20:40'ı aç`.

`/yt-...` komutları Claude Code eklentisiyle gelir. Diğer MCP istemcilerinde aynı iş akışları için [MCP prompt'larını](#skilller-ve-slash-komutları) kullanın veya isteğinizi düz cümleyle yazın.

## Örnek

Test sırasında yakalanmış gerçek çıktı; uydurma değil. 55 saniyelik Türkçe bir Shorts videosunun transkript üst verisi (`docs/benchmark-data/ours-2026-12-17.json` dosyasından):

```json
{"video_id": "rnZ_rEMj6ms", "language": "tr", "language_name": "Turkish (auto-generated)",
 "kind": "auto", "is_translation": false, "translated_from": null,
 "source": "youtube-timedtext", "fetched_at": 1797486853}
```

Aynı çalıştırmada: 24 segment, id'ler kesintisiz, 5 sn'den büyük boşluk yok, ilk soğuk çekim 1,127 sn, önbellekteki ilk sayfa 3,2 ms.

Türkçe bir test cümlesinin yerel konuşma tanıması (macOS `say` sesi, mlx-whisper `base`, `docs/test-reports/phase4-e2e.md` dosyasından):

```text
spoken: Merhaba, bu yerel konuşma tanıma için kısa bir deneme. Bugün hava çok güzel ve güneşli.
base:   Merhaba, bu yer al konuşma tanımayı için kısa bir deneme, bugün hava çok güzel ve güneşli.
```

Söylenen kelimelerin %87'si bulundu. Bu tek, temiz, sentetik bir cümledir; gerçek konuşmada sonuç daha kötü olur.

## Mimari

Sunucu yerelde stdio üzerinden çalışır ve hiçbir zaman LLM çağırmaz: dil işini kendi Claude'unuz yapar. YouTube'un herkese açık altyazı parçasından, isteğe bağlı anahtarlarla resmi API'lerden okur ve her şeyi SQLite'ta önbelleğe alır. Ayrıntılar için [docs/architecture.md](docs/architecture.md) dosyasına bakın.

```mermaid
flowchart TD
  A["Claude / MCP istemcisi"]
  subgraph S["youtube-super-mcp (yerel)"]
    T["Araçlar"]
    C["Arama, parçalama"]
    M["Yerel medya"]
    DB[("SQLite önbelleği")]
    G["Kota, hız sınırı"]
  end
  subgraph Y["YouTube"]
    TT["Altyazılar"]
    DAPI["Data API"]
    AAPI["Analytics API"]
    OE["oEmbed"]
  end
  A <-->|"stdio"| S
  T --> C
  T --> M
  C <--> DB
  C --> G
  G --> TT
  G --> DAPI
  G --> AAPI
  G --> OE
```

## Araçlar (21)

<details>
<summary><b>21 aracın tamamı</b></summary>

| Araç | Ne yapar | Gerekenler |
|---|---|---|
| **Transkript ve arama** | | |
| `get_transcript` | Zaman damgalı transkript (`text`, `segments`, `srt`, `vtt`), sayfalı, kaynak etiketli. İsteğe bağlı `translate_to`. | yok |
| `list_transcript_languages` | Videonun altyazı parçaları ve YouTube çeviri hedeflerinin kısmi listesi (`translation_targets_partial`). | yok |
| `search_transcript` | Tek bir transkriptte anahtar kelime veya bulanık arama; bağlam ve `&t=` bağlantılarıyla. | yok |
| `get_chunks` | Transkripti bölümlere (chapters) veya token boyutuna göre parçalar. Bölümler API anahtarı ister; anahtarsız token parçaları ve bir uyarı gelir. | bölümler için anahtar |
| `get_moment_signals` | Klip anı seçmek için ölçülebilir sinyaller (konuşma yoğunluğu, duraklar, sorular, kancalar). Karar Claude'undur. | `chapter_start` için anahtar |
| `index_videos` | Çok sayıda videonun transkriptini çekip yerel tam metin dizinine önbellekler. | `source=playlist/channel` için anahtar |
| `search_library` | Dizinlenmiş tüm videolarda tam metin arama. | yok |
| **Altyazı** | | |
| `export_subtitles` | SRT/VTT yazar; isteğe bağlı olarak segment id'siyle eşleşen Claude çevirilerini ekler; zaman damgaları korunur. | yok |
| **Kanal ve kütüphane** | | |
| `get_video_info` | Başlık, kanal, istatistikler, etiketler, bölümler. Anahtarsız: yalnızca başlık, kanal ve küçük resim (oEmbed). | anahtar (isteğe bağlı) |
| `get_channel_info` | Bir kanalın herkese açık bilgisi (ID, `@handle` veya URL). | `YOUTUBE_API_KEY` |
| `list_videos` | Oynatma listesini, kanalın yüklemelerini veya bir aramayı listeler (`source=playlist/channel/search`). Arama küçük bir günlük kovayı kullanır. | `YOUTUBE_API_KEY` |
| **Yorumlar** | | |
| `get_comments` | Yorumlar (`top`, `recent`, `questions`), isteğe bağlı yanıtlar. | `YOUTUBE_API_KEY` |
| **Trendler ve istatistik** | | |
| `get_trending` | Bölge ve kategoriye göre en popüler videolar. | `YOUTUBE_API_KEY` |
| `track_stats` | İzlenme/beğeni/yorum anlık görüntülerini kaydeder (`mode=snapshot`) ve geçmişi okur (`mode=history`, yerel, anahtarsız). | `snapshot` için anahtar |
| **Yerel medya** | | |
| `transcribe_local` | Yerel ses/video dosyasında Whisper ile konuşmadan metne. Hiçbir şey indirmez. | `[asr]`, ffmpeg |
| `extract_frames` | Yerel videodan anahtar kareler (sahne veya aralık), isteğe bağlı OCR. | ffmpeg; `ocr=true` için `[vision]` |
| `cut_clips` | Yerel videodan ffmpeg ile klip keser; isteğe bağlı 9:16 kırpma ve gömülü altyazı. | ffmpeg (altyazı için libass) |
| `download_media` | Haklarına sahip olduğunuz TEK bir videonun ses/videosunu indirir. Varsayılan olarak kapalı. | `[download]`, `ALLOW_MEDIA_DOWNLOAD=true`, `rights_confirmed=true` |
| **Kendi kanalınız (OAuth)** | | |
| `my_channel_analytics` | Kendi kanalınız için YouTube Analytics (`overview`, `daily`, `top_videos`, `traffic_sources`, `countries`, `retention`). Salt okunur. | OAuth girişi |
| `post_comment_reply` | Kendi kanalınızdaki tek bir yoruma yanıt verir. İki adımlı, onaylı. | OAuth `--write`, `ALLOW_YOUTUBE_WRITE=true` |
| **Durum** | | |
| `server_status` | Yapılandırma bayrakları (sırlar asla), kovaya göre kota, önbellek boyutu, sürümler. | yok |

</details>

Video; URL (`watch`, `youtu.be`, `shorts`, `live`, `embed`) veya 11 karakterlik çıplak ID olarak verilebilir.

## Skill'ler ve slash komutları

Komutlar bir videoyu özetler, çevirir ve sorularınızı yanıtlar; ders notu, tarif, adım, kod, ürün ve sponsor bilgisini çıkarır; yorumları inceler; kendi videonuz için SEO, kapak ve Shorts fikirleri hazırlar. Yanıtlar, yazdığınız dilde gelir.

0.1.x'ten geçiyorsanız: skill adları 0.2.0'dan önce Türkçeydi. Eski ve yeni adlar [değişiklik günlüğünde](CHANGELOG.md).

Eklenti 13 Claude Code skill'i getirir. Aynı 13 iş akışı, diğer MCP istemcileri için MCP prompt'ları olarak da vardır; prompt adları aşağıdadır. Skill'ler bir YouTube URL'si veya ID'si alır, çoğu isteğe bağlı bir dil de alır.

<details>
<summary><b>13 skill ve MCP prompt</b></summary>

| Skill | MCP prompt | Ne yapar |
|---|---|---|
| `/yt-summary` | `summary` | Zaman damgalı ana noktalar ve bölüm bölüm özet. |
| `/yt-translate <dil> <video>` | `translate` | Transkripti başka dile çevirir; özgün zaman damgalı SRT. |
| `/yt-ask <video> <soru>` | `ask` | Soruyu yalnızca transkripte dayanarak, zaman bağlantılarıyla yanıtlar. |
| `/yt-notes` | `notes` | Zaman damgalı, yapılandırılmış ders notları. |
| `/yt-comments` | `comment_insights` | Yorum temaları, duygu, sık sorulan sorular, yanıt taslakları (asla gönderilmez). |
| `/yt-recipe` | `recipe_card` | Tarif kartı: malzemeler, bağlantılı adımlar, ipuçları. |
| `/yt-steps` | `tutorial_steps` | Eğitim videosundan ön koşullar, araçlar ve numaralı adımlar. |
| `/yt-code` | `code_extraction` | Programlama videosunda gösterilen veya dikte edilen kod. |
| `/yt-products` | `product_list` | Anılan ürünler ve markalar, sponsor sinyalleriyle. |
| `/yt-sponsors` | `sponsor_segments` | Sponsor okumaları, entegrasyonlar ve kendi tanıtımı; başlangıç/bitiş bağlantılarıyla. |
| `/yt-seo` | `seo_pack` | Kendi videonuz için: başlık seçenekleri, bölümlü açıklama, etiketler, hashtag'ler. |
| `/yt-thumbnail` | `thumbnail_brief` | Kendi videonuz için: gerçek anlara bağlı üç kapak fikri. |
| `/yt-shorts` | `shorts_plan` | `cut_clips` için kanca, altyazı ve kesim listesiyle 3-5 Shorts planı. |

</details>

Çıktı dili mesajlarınızın diline veya verdiğiniz dile uyar.

## Yapılandırma

Bunları ortam değişkeni olarak veya MCP istemcinizin `env` bloğunda verin. Bkz. [.env.example](.env.example).

> [!WARNING]
> Gerçek değerleri asla commit etmeyin.

<details>
<summary><b>Tüm yapılandırma değişkenleri</b></summary>

| Değişken | Varsayılan | Anlamı |
|---|---|---|
| `YOUTUBE_API_KEY` | boş | YouTube Data API v3 anahtarı. İsteğe bağlı. Anahtarsız da transkriptler ve oEmbed temelleri çalışır. |
| `ALLOW_MEDIA_DOWNLOAD` | `false` | `download_media`'ya izin verir. YouTube Hizmet Şartları'nı ihlal edebilir. `true/false`, `1/0`, `yes/no` kabul eder. |
| `ALLOW_YOUTUBE_WRITE` | `false` | YouTube'a yazmaya (yorum yanıtı) izin verir. Her yazma ayrıca çağrı başına onay ister. |
| `YTSM_CACHE_DIR` | platform önbellek dizini (macOS: `~/Library/Caches/youtube-super-mcp`) | Önbelleğin yeri. |
| `YTSM_QUOTA_BUDGET` | `100` | Bu sunucunun kullanabileceği günlük API kotasının yüzdesi (1-100). |
| `YTSM_PROXY_URL` | boş | Transkript istekleri için isteğe bağlı HTTP(S) proxy. Yalnızca ayarlanırsa kullanılır. |
| `YTSM_TIMEDTEXT_RPS` | `1.0` | Saniyedeki en fazla transkript isteği. |
| `YOUTUBE_OAUTH_CLIENT_ID` | boş | Kendi kanalınız için OAuth istemci ID'si (Desktop app türü). |
| `YOUTUBE_OAUTH_CLIENT_SECRET` | boş | OAuth istemci sırrı. |
| `YTSM_TOKEN_PATH` | `<kullanıcı yapılandırma dizini>/youtube-super-mcp/oauth_token.json` | Token dosyasının yeri (mod 0600). |

</details>

### API anahtarınızı ayarlama

`YOUTUBE_API_KEY` (ve diğer değişkenleri) nasıl ayarlayacağınız, sunucuyu nasıl kurduğunuza bağlıdır.

- **Eklenti.** Değişkenleri Claude Code'u başlatan kabukta ayarlayın, örneğin kabuk profilinize `export YOUTUBE_API_KEY=YOUR_KEY` yazın. Eklentinin sunucusu Claude Code'un ortamını devralır.
- **Claude Code'da düz MCP.** Değişkeni sunucu adından sonra `-e` ile verin (sunucu adından önce yazılırsa `-e` adı da yutar):

  ```bash
  claude mcp add youtube-super-mcp -e YOUTUBE_API_KEY=YOUR_KEY -- uvx youtube-super-mcp
  ```

  `claude mcp add` varsayılan olarak `local` kapsamı kullanır (yalnızca bu proje). Tüm projeler için `-s user` ekleyin.
- **Claude Desktop.** Yukarıda gösterilen `env` bloğunu kullanın.

## YouTube Data API anahtarı

Anahtar ücretsizdir ve isteğe bağlıdır. Almak için: Google Cloud Console'u açın, bir proje oluşturun veya seçin, "YouTube Data API v3"ü etkinleştirin, sonra APIs & Services > Credentials altında bir API anahtarı oluşturun. Anahtarı `YOUTUBE_API_KEY` olarak ayarlayın.

Açtıkları:

- **Bölümler (chapters).** Bölümler video açıklamasındadır ve açıklama yalnızca Data API ile alınabilir. Sayfa kazıması yapmıyoruz. Anahtarsız `get_chunks` bir uyarıyla token parçalarına döner, `get_moment_signals` bölüm sinyalini veremez.
- Tam video bilgisi ve istatistikler (`get_video_info`).
- Yorumlar (`get_comments`).
- Kanal ve oynatma listesi verisi (`get_channel_info`, `list_videos`, oynatma listesinden veya kanaldan `index_videos`).
- Trendler (`get_trending`) ve istatistik anlık görüntüleri (`track_stats`).

Kota: Data API günde 10.000 birim verir (Pasifik Saati ile gece yarısı sıfırlanır). Çoğu okuma 1 birim tutar. `search.list` (`list_videos` içinde `source=search`) günde 100 çağrılık ayrı bir kovaya sahiptir. Sonuçlar önbelleğe alınır; önbellek isabeti kota harcamaz. `server_status` ne kadar kullandığınızı gösterir. `YTSM_QUOTA_BUDGET` bu sunucunun harcayabileceği payı sınırlar.

## Kendi kanalınız (OAuth)

İsteğe bağlı. Yalnızca `my_channel_analytics` ve `post_comment_reply` için gerekir. Google Cloud Console'da "Desktop app" türünde bir OAuth istemcisi oluşturun, YouTube Data API v3 ve YouTube Analytics API'yi etkinleştirin, kendinizi test kullanıcısı olarak ekleyin ve `YOUTUBE_OAUTH_CLIENT_ID` ile `YOUTUBE_OAUTH_CLIENT_SECRET` değişkenlerini ayarlayın. Bunları hem `auth login` çalıştırdığınız kabukta hem de sunucunun ortamında ayarlayın ([API anahtarınızı ayarlama](#api-anahtarınızı-ayarlama)). Sonra:

<details>
<summary><b>OAuth giriş komutları</b></summary>

```bash
youtube-super-mcp auth login            # tarayıcı açar; salt okunur erişim
youtube-super-mcp auth login --write    # yalnızca yorum yanıtı istiyorsanız
youtube-super-mcp auth status           # giriş yapıldı mı? hangi izinler?
youtube-super-mcp auth logout           # token'ı Google'da iptal eder ve yerel dosyayı siler
```

`youtube-super-mcp` yalnızca bir araç olarak kurarsanız PATH'te olur: `uv tool install youtube-super-mcp`. Aksi halde uvx ile çalıştırın, örneğin `uvx youtube-super-mcp auth login`, ya da kaynak klonunda başına `uv run` ekleyin. Token dosyası mod 0600 ile saklanır.

</details>

> [!NOTE]
> Yorum yanıtı iki adımlıdır. İlk çağrı bir önizleme ve bir `confirmation_id` döndürür (10 dakika geçerli). Siz açıkça onaylayınca, aynı metin ve `confirmation_id` ile yapılan ikinci çağrı yanıtı gönderir. `ALLOW_YOUTUBE_WRITE=true` ve `--write` ile giriş gerekir. Çağrı başına tek yanıt. Toplu veya otomatik yanıt yoktur; açık onayınız olmadan YouTube'a hiçbir şey gönderilmez.

## Altyazısız videolar

Varsayılan olarak indirme yoktur. İki yol var:

1. Ses veya video dosyasını kendiniz edinin, sonra yerel yolda `transcribe_local` çalıştırın. `[asr]` ekstrası ve ffmpeg gerekir.
2. Yalnızca size ait veya indirme izniniz olan içerik için: `ALLOW_MEDIA_DOWNLOAD=true` ayarlayın, `download_media`'yı `rights_confirmed=true` ile çağırın, sonra kaydedilen dosyada `transcribe_local` çalıştırın. `[download]` ve `[asr]` ekstraları gerekir.

`download_media` özel, yaş kısıtlı, üyelere özel, ücretli, canlı ve DRM korumalı videoları reddeder; çerez veya oturum kullanmaz. Bkz. [Hukuk ve etik](#hukuk-ve-etik).

## Hız sınırları ve istek bütçesi

> [!WARNING]
> Transkriptler YouTube'un herkese açık timedtext uç noktasından gelir. Bu **resmi bir API değildir**. Haber vermeden değişebilir veya sizi engelleyebilir.

Sunucunun sizin için yaptıkları:

- Her şeyi önbelleğe alır. Önbellek isabeti ağ isteği ve kota harcamaz.
- Transkript isteklerini sınırlar (`YTSM_TIMEDTEXT_RPS`, varsayılan saniyede 1).
- Devre kesicisi vardır. IP engeli yanıtında 10 dakika çağrı yapmaz ve ipuçlarıyla `IP_BLOCKED` döndürür.
- İsteğe bağlı proxy kullanır (`YTSM_PROXY_URL`), yalnızca siz ayarlarsanız.

> [!NOTE]
> Testlerimizde bir akşamda yaklaşık 90 istek geçici bir IP engeline yol açtı (ertesi gün kalktı). Bu yüzden toplu işleri küçük tutun, önbelleğe güvenin ve `index_videos`'u makul bir `max_per_call` ile kullanın. YouTube ayrıca altyazı çevirisi isteklerine (`translate_to`) 429 ile yanıt verir; çeviriyi Claude'a yaptırmak daha iyidir.

### Çeviri

`list_transcript_languages`, `translation_targets_partial` alanını döndürür. Liste kısmidir: YouTube genellikle yaklaşık 150 hedef sunar, biz çoğu zaman daha azını görürüz (testlerimizde 1-16). Tam liste sanmayın. Önerilen yol, özgün transkripti alıp çeviriyi Claude'a yaptırmaktır: `/yt-translate` kullanın, `export_subtitles` zaman damgalarını korur.

## Hukuk ve etik

> [!WARNING]
> **Medya indirme varsayılan olarak KAPALIDIR** ve YouTube Hizmet Şartları'nı ihlal edebilir. Yalnızca size ait veya indirme izniniz olan içerik için açın.

- DRM veya erişim kısıtlamalarını aşma yoktur. Özel, yaş kısıtlı veya ücretli içerik yoktur.
- Çıktılar kişisel kullanım ve analiz içindir. Transkriptleri yeniden yayımlamayın.
- Açık onayınız olmadan YouTube'a hiçbir şey gönderilmez. Toplu yanıt yok, spam yok.
- Transkriptler resmi olmayan herkese açık bir uç nokta kullanır. Nasıl kullandığınızdan siz sorumlusunuz.

## Neyi yanlış yaptım, nasıl düzelttim

| Hata | Nasıl fark ettim | Çözüm | Sürüm |
|---|---|---|---|
| Herkes için yaptığım bir araçta komut adları Türkçeydi (`/yt-ozet`). | Kendim kullanırken. | İngilizce adlar, örneğin `/yt-summary`. | 0.2.0 |
| Özet, 22 dakikalık bir videoda arama aracını 15 kez çağırıyordu (toplam 18 araç çağrısı). | Tek bir gerçek kullanımda. Geçen yüzlerce test bunu göstermedi. | Zamanları doğrudan transkriptten okuyor: aynı videoda 3 araç çağrısı, hiç arama yok. | 0.2.0 |
| Bölümü olmayan kısa videolarda her ana nokta aynı saniyeye bağlanıyordu. | GitHub'dan sıfırdan kurup yeni bir kullanıcı gibi denerken. | Her ana nokta için bir arama. Bağlantılar düzeldi ama yukarıdaki 15 aramaya bu yol açtı. | 0.1.0 |
| Reddedilen altyazı çevirisi IP engeli sayılıyor, bütün transkript istekleri 10 dakika duruyordu. | Gerçek YouTube'a karşı yapılan testlerde. | Artık ayrı bir hata ve hiçbir şeyi durdurmuyor. | 0.1.0 |
| Bir akşamda yaklaşık 90 transkript isteği gönderdim ve YouTube IP adresimi geçici olarak engelledi. | İstekler `IP_BLOCKED` hatası vermeye başladı. | Önbellek, hız sınırı ve devre kesici zaten vardı ama engeli önlemedi. Yalnızca istek sayısını azaltır ve engelden sonra istekleri durdururlar. Bir [istek bütçesi uyarısı](#hız-sınırları-ve-istek-bütçesi) ekledim. | 0.1.0 |

Hâlâ çözülmemiş olanlar [Dürüst sınırlar](#dürüst-sınırlar) bölümünde. Yanlış olan başka bir şey mi buldunuz? Lütfen [issue açın](https://github.com/yasinkocakdev/youtube-super-mcp/issues).

## Dürüst sınırlar

[docs/benchmark.md](docs/benchmark.md) dosyasındaki "Where we lose" bölümünden:

- Altyazısı olmayan herkese açık videolar için otomatik konuşma tanıma yok (barındırılan araçlar yapar; biz yalnızca yerel dosyaları veya isteğe bağlı indirmeleri çeviriyoruz).
- Çeviri hedef listesi eksiktir.
- Kurulum barındırılan bir bağlayıcıdan ağırdır: Python, uv ve yerel kurulum gerekir.
- Bölümler Data API anahtarı ister.
- Konuşmacı etiketi yok.
- Uzun Türkçe videolarda yazım hatalı arama en zayıf arama durumudur (bulanık modda ilk 3'te 3/5).
- Özel veri yok (arama hacmi, sponsor veya içerik üretici veritabanları).
- IP hız sınırları sizin üzerinizdedir. Barındırılan servisler bunu kullanıcıları adına karşılar.
- Yerel konuşma tanıma yalnızca temiz sentetik konuşmada ölçüldü.

## Glama kaydı

[![youtube-super-mcp Glama'da](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp/badge)](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp)

Sunucu [Glama](https://glama.ai/mcp/servers/yasinkocakdev/youtube-super-mcp) üzerinde listeleniyor. Kurmadan önce orada araçlarına bakabilir, kalite puanını görebilir ve [MCP Inspector](https://glama.ai/mcp/inspector) ile çevrim içi deneyebilirsiniz.

## Geliştirme

```bash
bash scripts/check.sh    # ruff, ruff format --check, mypy, pytest (birim testleri)
uv run pytest            # yalnızca birim testleri (varsayılan: -m "not live")
uv run pytest -m live    # canlı testler: gerçek ağa (YouTube) gider
```

Canlı testleri seyrek çalıştırın (yukarıdaki hız sınırı notlarına bakın).

- [CONTRIBUTING.md](CONTRIBUTING.md)
- [SECURITY.md](SECURITY.md)
- [CHANGELOG.md](CHANGELOG.md)
- [docs/architecture.md](docs/architecture.md)
- [docs/benchmark.md](docs/benchmark.md)
- [docs/performance-report.md](docs/performance-report.md)

## Lisans

MIT. Bkz. [LICENSE](LICENSE).
