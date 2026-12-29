# Voshio Processing API — V1.0

سرویس مستقل تبدیل صوت به متن و تولید صورت‌جلسه. این سرویس مدیریت حساب کاربری، ورود، پرداخت و اعتبار را انجام نمی‌دهد؛ بک‌اند اصلی ووشیو مسئول آن‌ها و کنترل دسترسی کاربران به جلسه است.

## اجرا روی لینوکس با Docker Compose

پیش‌نیاز: Docker و Compose. سرور پیشنهادی برای پایلوت: ۲ vCPU، ۴ گیگابایت RAM، حداقل ۴۰ GB دیسک (تخمین اولیه، نه نتیجه تست فشار).

```bash
cp .env.example .env
# مقادیر کلیدها را در فایل .env تنظیم کنید
docker compose up -d --build
docker compose logs -f voshio
```

متغیرهای محیطی:
- `VOSHIO_API_KEY`: کلید مستقل سرویس؛ یک مقدار تصادفی طولانی و محرمانه انتخاب کنید.
- `AZURE_SPEECH_ENDPOINT`: آدرس HTTPS Resource، بدون مسیر. نمونه Sweden Central در فایل نمونه.
- `AZURE_SPEECH_KEY`: کلید Speech همان Resource.
- `OPENROUTER_API_KEY`: کلید تولید صورت‌جلسه؛ مدل ثابت `openai/gpt-6.2-sol`.
- `MAX_CONCURRENT_JOBS`: پیش‌فرض ۲، مجموع هر دو نوع پردازش.
- `MAX_UPLOAD_BYTES`: سقف کل فایل‌های ورودی (۵۰۰MB پیش‌فرض)؛ فایل نهایی باید کمتر از ۲۴۹MB و مجموع زمان کمتر از ۲ ساعت باشد.
- `MAX_AUDIO_FILES`: پیش‌فرض ۲۰ فایل.
- `MOCK_PROVIDERS`: فقط برای تست محلی ۱؛ محیط واقعی حتماً ۰.

آدرس محلی: http://127.0.0.1:8000/docs (Swagger)، http://127.0.0.1:8000/health.

**در استقرار واقعی** پورت تنها روی localhost باز است. بک‌اند اصلی را از شبکه خصوصی یا Reverse Proxy دارای HTTPS و محدودیت حجم/نرخ درخواست متصل کنید. برای درخواست‌های multipart حداکثر حجم مناسب و timeout آپلود را تنظیم کنید؛ API کلید سرویس به مصرف‌کننده نهایی ندهید. این نسخه یک سرویس تک‌نمونه‌ای با یک Uvicorn process و صف پایدار SQLite است؛ برای چند replica به صف/ذخیره‌سازی مشترک و کنترل پردازش توزیع‌شده نیاز است.

## قرارداد API

هدر همه درخواست‌های غیر از `/health`: `X-API-Key: YOUR_SERVICE_KEY`.

| Method | Path | Purpose |
|---|---|---|
| POST | /v1/transcriptions | آپلود یک یا چند فایل و قرار دادن در صف |
| GET | /v1/jobs/{job_id} | وضعیت هر کار (متن یا صورت‌جلسه) |
| GET | /v1/meetings/{meeting_id}/transcription | بازیابی شناسه متن با شناسه جلسه |
| GET | /v1/transcriptions/{job_id}/result | متن کامل و گویندگان و زمان‌ها |
| POST | /v1/transcriptions/{job_id}/minutes | تولید صورت‌جلسه جدید از متن موجود |
| GET | /v1/minutes/{job_id}/result | صورت‌جلسه Markdown و هزینه و توکن‌ها |
| POST | /v1/jobs/{job_id}/retry | اجرای مجدد فقط کار ناموفق با تأیید احتمال هزینه مضاعف |

### ۱. آپلود

```bash
curl -X POST http://127.0.0.1:8000/v1/transcriptions \
  -H 'X-API-Key: YOUR_SERVICE_KEY' \
  -F 'meeting_id=meeting-123' -F 'title=جلسه برنامه‌ریزی' \
  -F 'files=@part1.m4a' -F 'files=@part2.mp3'
```

ترتیب فیلدهای files، ترتیب زمانی قطعات در جلسه است. قطعه‌ها به یک FLAC واحد (۱۶kHz mono) تبدیل و بدون ایجاد سکوت یا هم‌پوشانی مصنوعی به هم چسبانده می‌شوند. یک فایل سازگار بدون تغییر ارسال می‌شود. کل صوت **در یک درخواست Azure MAI-Transcribe-2.5** همراه diarization و timestamp پردازش می‌شود؛ اگر محدودیت زمانی/حجمی را رد کند خطا می‌گیرد و تقسیم خودکار ندارد. HTTP 202 و `upload_status: completed` فقط پس از ذخیره کامل فایل‌های دریافتی صادر می‌شود. شناسه `job_id` برای رهگیری است. ارسال مجدد همان meeting_id با 409 و بازیابی از مسیر GET مدیریت می‌شود.

### ۲. وضعیت

```bash
curl -H 'X-API-Key: YOUR_SERVICE_KEY' http://127.0.0.1:8000/v1/jobs/JOB_ID
```

وضعیت: queued / running / succeeded / failed. فیلد stage: queued، preparing_audio، merging_audio، uploading_to_azure، transcribing، saving_transcript، generating_minutes، saving_minutes، completed، failed. عدد progress نشان‌دهنده مرحله و پیشرفت واقعی ارسال به Azure است؛ Azure و Sol درصد پیشرفت داخلی مدل اعلام نمی‌کنند؛ حین انتظار مدل، درصد به‌صورت ثابت می‌ماند و سرویس درصد ساختگی تولید نمی‌کند. وضعیت خطا دارای error_code و error_message است. پردازش failed خودکار تکرار نمی‌شود تا احتمال هزینه تکراری کم شود؛ اگر سرویس در میانه کار restart شود وضعیت interrupted ثبت می‌شود. job_id را برای retry حفظ کنید.

### ۳. متن کامل

```bash
curl -H 'X-API-Key: YOUR_SERVICE_KEY' http://127.0.0.1:8000/v1/transcriptions/JOB_ID/result
```

خروجی JSON: meeting_id، title، duration_seconds، text، speakers، turns شامل id، speaker_id، start_ms، end_ms، text. شناسه گوینده واقعی به معنی نام شخص نیست؛ هویت نامعلوم حدس زده نمی‌شود.

### ۴. تولید صورت‌جلسه

```bash
curl -X POST http://127.0.0.1:8000/v1/transcriptions/JOB_ID/minutes \
 -H 'X-API-Key: YOUR_SERVICE_KEY' -H 'Content-Type: application/json' \
 -d '{"profile":{"name":"حامد","roles":["مدیرعامل"],"priorities":["ریسک‌ها","هزینه‌ها"],"detail_level":"detailed"},"language":"fa"}'
```

تمام فیلدهای پروفایل اختیاری‌اند؛ برای خروجی بدون شخصی‌سازی `{}` ارسال کنید. مقادیر language: fa، en، ar. نقش‌ها و اولویت‌ها لیست متن کوتاه هستند (شامل گزینه‌های «سایر»)، نه دستور مدل. فیلدهای اضافی از جمله instruction و prompt پذیرفته نمی‌شوند. پرامپت پایه v3 و لایه personalization v2 آخرین نسخه‌های توافق‌شده‌اند، در پوشه prompts مستقل نگهداری می‌شوند و فقط مدیر سرویس می‌تواند آن‌ها را تغییر دهد. پاسخ شناسه کار جدید است. یک جلسه می‌تواند چند صورت‌جلسه برای خوانندگان مختلف داشته باشد، بدون تماس مجدد با Azure. هر POST جدید minutes می‌تواند هزینه مدل داشته باشد؛ بدون دیدن status درخواست قبلی، دوباره ارسال نکنید.

### ۵. دریافت صورت‌جلسه

```bash
curl -H 'X-API-Key: YOUR_SERVICE_KEY' http://127.0.0.1:8000/v1/minutes/MINUTES_JOB_ID/result
```

خروجی JSON حاوی markdown، مدل، نسخه دستور، usage، cost_usd (اگر ارائه‌دهنده گزارش کند)، شناسه جلسه و پردازش متن است. Markdown عین خروجی مدل است و عمداً ساختار تثبیت‌شده v3 را به JSON استخراجی تبدیل نکرده‌ایم. بک‌اند اصلی مسئول ذخیره و نمایش نهایی و ویرایش است.

## لاگ، حریم خصوصی و نگهداری

JSON Lines در stdout و `/data/events.jsonl` با rotation پنج فایل ۱۰ MB. رویداد HTTP، status، request ID در X-Request-ID، job ID در رویدادهای پردازش، مرحله، زمان، حجم، هزینه اعلام‌شده، اطلاعات خطا و شناسه پاسخ OpenRouter. بدنه درخواست، API keys، متن جلسه و پروفایل در لاگ عمومی ثبت نمی‌شوند. داده صوتی و خروجی هر پردازش در /data/jobs ذخیره می‌شود؛ این نسخه حذف خودکار/TTL ندارد. مدیر باید نگهداری، حذف، رمزگذاری دیسک، backup و دسترسی فایل‌ها را مطابق سیاست ووشیو تنظیم کند؛ از داده واقعی با رضایت و سیاست مناسب استفاده کند. هزینه Azure از پاسخ مدل قابل استخراج نیست و null می‌ماند. داده برای سرویس ابری Azure و OpenRouter ارسال می‌شود؛ تنظیم deny data_collection در OpenRouter موجود است، اما سیاست نگهداری هر ارائه‌دهنده را پیش از عرضه عمومی بررسی کنید.

## تست توسعه

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt httpx
PYTHONPATH=. python tests/test_api.py
```

تست بدون تماس پولی: دو فایل WAV با نرخ نمونه‌برداری متفاوت، ادغام زمانی، احراز هویت، صف و وضعیت، متن، دو پروفایل صورت‌جلسه، رد دستور آزاد، شناسه جلسه تکراری و پیام خطا. تست واقعی با کلیدهای محیط خودتان و فایل مجاز لازم است. این بسته نه روی سرور نصب شده، نه کلید کسی را ثبت کرده و نه از API پولی استفاده کرده است.
