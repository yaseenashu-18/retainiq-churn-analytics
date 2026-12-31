<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RetainAI — We are sorry…</title>
<link href="https://fonts.googleapis.com/css2?family=Lexend:wght@400;600;800&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:linear-gradient(160deg,#FFF7ED,#F8FAFC 55%,#FFF1E6);font-family:Lexend,system-ui,sans-serif;color:#0F172A;display:flex;align-items:center;justify-content:center;padding:20px}
.card{background:none;border:0;box-shadow:none;padding:10px 6px;max-width:520px;width:100%;text-align:center}
.logo{text-align:left;font-size:22px;font-weight:800;margin-bottom:8px}.logo span{color:#EA580C}
img.art{width:100%;border-radius:18px;display:block}
h1{font-size:25px;margin:20px 0 10px;letter-spacing:-.02em}
p{color:#334155;line-height:1.65;font-size:14.5px;margin:0 4px}
a.btn{display:block;background:#F04E23;color:#fff;text-decoration:none;font-weight:700;border-radius:999px;padding:15px;margin-top:22px;font-size:15px}
a.alt{display:block;color:#F04E23;text-decoration:none;font-weight:600;margin-top:14px;font-size:14px}
</style></head><body><div class="card">
<div class="logo">Retain<span>AI</span></div>
<img class="art" src="https://retainai.duckdns.org/assets/error-session.jpg" alt="">
<h1>We are sorry…</h1>
<p><#if message?? && message.summary??>${message.summary}<#else>Restart login cookie not found. It may have expired; it may have been deleted or cookies are disabled in your browser. If cookies are disabled then enable them. Click Back to Application to login again.</#if></p>
<#if client?? && client.baseUrl??>
<a class="btn" href="${client.baseUrl}">Back to Application</a>
<#else>
<a class="btn" href="https://retainai.duckdns.org/">Back to Application</a>
</#if>
<a class="alt" href="https://retainai.duckdns.org/">Go back to safety</a>
</div></body></html>
