# Privacy Notice — doc4ai

*Last updated: 27 December 2026*

This notice explains how **doc4ai** handles data when you use the service,
in accordance with the Brazilian General Data Protection Law (Law No.
13,709/2018 – LGPD) and, for users in the European Union, the General Data
Protection Regulation (GDPR).

## Who is responsible (controller)

- **Controller:** Claudio Ulisse ([github.com/claulis](https://github.com/claulis))
- **Contact:** [open an issue](https://github.com/claulis/doc4ai/issues) in the
  project's GitHub repository. Issues are public: say only that you have a
  privacy request, without personal data or files, and we will arrange a
  private way to continue.

## Summary

doc4ai converts the file you upload and **deletes it immediately after
conversion**. We do not keep your files or send them to any AI, OCR, or
transcription service: conversion runs on the application's own server,
which is hosted by Render, outside Brazil.

## What data is processed and why

| Data | Purpose | Legal basis (LGPD / GDPR) | Retention |
|------|---------|---------------------------|-----------|
| **Uploaded file** (may contain personal data you included) | Perform the Markdown conversion you requested | Performance of the data subject's request / legitimate interest — LGPD art. 7(V)/(IX); GDPR art. 6(1)(b)/(f) | **None** — the file is deleted right after conversion. If the server fails midway, a temporary copy may remain until its next restart, which wipes the temporary disk |
| **IP address** | Prevent abuse (limit of 10 requests/minute) and security | Legitimate interest — LGPD art. 7(IX)/art. 10; GDPR art. 6(1)(f) | Kept in memory for about one minute, only for rate limiting |
| **Essential cookies** (`csrftoken` and, if you change the language, `django_language`) | Request security (CSRF protection) and your language choice | Legitimate interest / technical necessity | `csrftoken`: one year; `django_language`: until you close the browser |

We do not use analytics, tracking, or advertising cookies. Your light/dark
theme choice is saved only in your browser and is not sent to us.

## Hosting and international transfer

The website runs on servers of [Render](https://render.com), a company based
in the United States, which processes data on our behalf as the hosting
provider. Render [has no region in Brazil](https://render.com/docs/regions),
so your file and IP address are processed abroad. This transfer is necessary
to perform the conversion you request (LGPD art. 33(IX), with art. 7(V)).

Render may keep its own technical logs, such as IP addresses. See its
[privacy policy](https://render.com/privacy) and
[data processing addendum](https://render.com/dpa).

If you do not want your file to leave your computer, use the
[desktop version](#desktop-version-offline).

## What we do NOT do

- We do **not store** uploaded files or converted content.
- We do **not sell** data, or share it with third parties other than the
  hosting provider described above.
- We do **not send** files to external AI, OCR, or transcription services — text
  recognition (OCR) is performed locally by Tesseract and conversion by
  MarkItDown, with no LLM client.
- We do **not log** the content of your files. Any operational logging is
  limited to technical information (e.g. the error code of a failed
  conversion), without the document's content.

## Audio files sent before 26 December 2026

Between 29 June and 26 December 2026, the website accepted MP3 and WAV files,
and the conversion library could send that audio to Google's speech
recognition service to transcribe it. Earlier versions of this notice did not
say so. We removed audio support on 26 December 2026.

We kept no copy of those files and no list of who sent them, so we cannot
contact users individually. If you sent audio in that period and have
questions, use the contact above. The desktop version never included this
transcription.

## Desktop version (offline)

The desktop version of doc4ai runs entirely on your machine, served on
`http://127.0.0.1` (local loopback). No data leaves your computer.

## Your rights

As a data subject, you have the rights set out in LGPD art. 18 (and, where
applicable, GDPR arts. 15–22): confirmation of processing, access,
correction, deletion, portability, and information about sharing, among
others. Because doc4ai does **not retain** your files after conversion,
there is no stored copy to access or delete afterward. For questions or to
exercise your rights, use the contact above.

## Responsibility for submitted content

You are responsible for holding the necessary rights over the content you
submit for conversion and for ensuring your use complies with applicable
law. See also [`DISCLAIMER.md`](./DISCLAIMER.md).

## Changes to this notice

This notice may be updated. **Important:** before doc4ai begins sending files
to any other external service (for example, Azure Document Intelligence or an
LLM provider), this notice must be revised to name that service and the rules
on international data transfers that apply (LGPD arts. 33–36; GDPR Chapter V).

---

## Short block for the footer / UI

```markdown
**Privacy:** doc4ai converts your file and deletes it right after
conversion. We do not keep it or send it to AI, OCR, or transcription
services. The website is hosted by Render, outside Brazil.
[Full Privacy Notice](./PRIVACY-NOTICE.md).
```
