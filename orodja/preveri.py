#!/usr/bin/env python3
"""Preizkus strani pred objavo - v pravem brskalniku (headless Edge).

    python orodja/preveri.py

Postreze docs/ na nakljucnih vratih in v enem zagonu Edga nalozi kazalo in
vsak recept, v slovenscini in anglescini, v 360 px sirokem okvirju
(ozek telefon). Za vsako stran preveri:

- JS napake (iz dnevnika brskalnika),
- da je stran izrisana (kazalo ima vnose, recept tabelo in hranila),
- da se stran na telefonu ne siri cez rob (vodoravni drsnik),
- v anglescini: da ni ostalo slovensko besedilo vmesnika,
- fotke: da se vse nalozijo, da se ogled odpre in zapre in da klik na
  fotko koraka ne odkljuka koraka,
- razlicice: da se vsaka izbere in izrise (tabela, hranila), brez
  slovenskega vmesnika v anglescini in brez sirjenja cez rob.

Izhodna koda 1 ob kateri koli tezavi. Edge je privzet v Windows; drugo pot
nastavi v okolju EDGE.
"""
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRAN = os.path.join(REPO, "docs")
EDGE = os.environ.get("EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
SIRINA = 360   # pogost Android; iPhone ima 375-430

# Besedilo vmesnika, ki se v anglescini ne sme pojaviti. Samo besede
# vmesnika - vsebina (npr. naslov vira "Slana pletenica ...") je lahko
# slovenska.
SLOVENSKO = [
    "Sestavine", "Postopek", "Količina", "Hranilna vrednost", "Vsi recepti",
    "Prični od začetka", "Izvozi kot sliko", "Beljakovine", "približno",
    "Po sestavinah", "Na porcijo", "Segrej pečico", "Časovnik", "V košarico",
    "Ni vračunano", "Išči po", "Počisti", "Kaj imaš doma", "receptov",
    "Recept ·", "Energija", "Manjka ena", "Beri po vrsticah", "Lahko skuhaš",
    "Kaj imam doma", "S temi sestavinami", "Manjkata dve", "imaš vse", "po inženirsko",
    "Fotografije", "Različica",
]

OVOJ = """<!DOCTYPE html><meta charset="utf-8"><pre id="izid">cakam</pre>
<script>
var strani = %s, SIRINA = %d, SLO = %s, izid = [];
function naslednja(i) {
  if (i >= strani.length) { document.getElementById('izid').textContent = 'IZID ' + JSON.stringify(izid); return; }
  var s = strani[i], f = document.createElement('iframe');
  f.style.cssText = 'width:' + SIRINA + 'px;height:800px;border:0';
  f.onload = function () {
    setTimeout(function () {
      var d = f.contentDocument, r = { stran: s.pot, jezik: s.jezik, tezave: [] };
      try {
        if (d.documentElement.scrollWidth > SIRINA + 2) r.tezave.push('sirse od telefona: ' + d.documentElement.scrollWidth + ' px');
        if (s.vrsta === 'recept') {
          if (!d.querySelector('table.recept')) r.tezave.push('ni tabele recepta');
          if (!d.querySelector('.hranila')) r.tezave.push('ni hranilne vrednosti');
        } else if (!d.querySelector('ul.kazalo a')) r.tezave.push('kazalo je prazno');
        if ((d.documentElement.getAttribute('lang') || '') !== s.jezik) r.tezave.push('lang=' + d.documentElement.getAttribute('lang'));
        if (s.jezik === 'en') {
          var besedilo = d.body.innerText;
          SLO.forEach(function (b) { if (besedilo.indexOf(b) !== -1) r.tezave.push('slovensko: "' + b + '"'); });
        }
        razlicice(d, s, r);
        /* fotke pod robom okvirja se nalagajo lenobno - za preizkus vse takoj */
        [].forEach.call(d.querySelectorAll('img[loading=lazy]'), function (im) { im.loading = 'eager'; });
      } catch (e) { r.tezave.push('preizkus ni uspel: ' + e.message); }
      /* pocakaj, da se vse fotke nalozijo ali javijo napako (najvec 4 s) -
         fiksen premor je pri 40 straneh v enem zagonu vcasih prekratek */
      var cakano = 0;
      (function cakaj() {
        var slike = d.querySelectorAll('.stran img');
        var vse = [].every.call(slike, function (im) { return im.complete; });
        if (!vse && cakano < 4000) { cakano += 100; setTimeout(cakaj, 100); return; }
        try { fotke(f, s, r); } catch (e) { r.tezave.push('preizkus fotk ni uspel: ' + e.message); }
        izid.push(r);
        /* zapiranje ogleda gre z history.back() - naj se umiri pred naslednjo stranjo */
        setTimeout(function () { f.remove(); naslednja(i + 1); }, 200);
      })();
    }, 700);
  };
  f.src = s.pot + (s.pot.indexOf('?') === -1 ? '?' : '&') + 'jezik=' + s.jezik;
  document.body.appendChild(f);
}
/* Razlicice: vsaka se izrise (tabela s sestavinami in koraki, hranila), stran
   se ne razsiri cez telefon, v anglescini ni slovenskega vmesnika. */
function razlicice(d, s, r) {
  var gumbi = d.querySelectorAll('.razlicice button');
  [].forEach.call(gumbi, function (g) {
    g.click();
    var ime = g.textContent;
    if (g.getAttribute('aria-pressed') !== 'true') r.tezave.push('razlicica "' + ime + '" se ne izbere');
    if (!d.querySelector('table.recept td.sestavina') || !d.querySelector('table.recept td.korak')) r.tezave.push('razlicica "' + ime + '": prazna tabela');
    if (!d.querySelector('.hranila')) r.tezave.push('razlicica "' + ime + '": ni hranilne vrednosti');
    if (d.documentElement.scrollWidth > SIRINA + 2) r.tezave.push('razlicica "' + ime + '": sirse od telefona');
    if (s.jezik === 'en') {
      var besedilo = d.body.innerText;
      SLO.forEach(function (b) { if (besedilo.indexOf(b) !== -1) r.tezave.push('razlicica "' + ime + '" slovensko: "' + b + '"'); });
    }
  });
  if (gumbi.length) gumbi[0].click();
}
/* Fotke: vse se nalozijo; ogled se odpre in z Esc zapre; fotka koraka ne
   odkljuka koraka. Najprej vidna fotka koraka (na 360 px je privzeto tabela). */
function fotke(f, s, r) {
  var d = f.contentDocument, w = f.contentWindow;
  [].forEach.call(d.querySelectorAll('.stran img'), function (im) {
    if (!im.complete || !im.naturalWidth) {
      r.tezave.push('fotka se ne nalozi (' + (im.complete ? 'napaka' : 'prepocasi') + '): ' +
                    (im.currentSrc || im.src).split('/').slice(-2).join('/'));
    }
  });
  var vidni = [].filter.call(d.querySelectorAll('.stran [data-f]'), function (el) { return el.offsetParent !== null; });
  var g = vidni.filter(function (el) { return el.classList.contains('fotka-koraka'); })[0] || vidni[0];
  if (!g) return;
  var korak = g.closest('[data-k]');
  g.click();
  var okno = d.querySelector('.fotke-okno');
  if (!okno || !okno.querySelector('img[src]')) { r.tezave.push('ogled fotk se ne odpre'); return; }
  d.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape' }));
  if (d.querySelector('.fotke-okno')) r.tezave.push('ogled fotk se z Esc ne zapre');
  if (korak && korak.classList.contains('opravljeno')) r.tezave.push('klik na fotko koraka odkljuka korak');
}
naslednja(0);
</script>"""


def main():
    strani = [("index.html", "kazalo")]
    for ime in sorted(os.listdir(os.path.join(STRAN, "recept"))):
        if ime.endswith(".html") and not ime.startswith("_"):
            strani.append(("recept/" + ime, "recept"))
    seznam = [{"pot": "/" + p, "vrsta": v, "jezik": j} for p, v in strani for j in ("sl", "en")]
    ovoj = OVOJ % (json.dumps(seznam), SIRINA, json.dumps(SLOVENSKO, ensure_ascii=False))

    class Streznik(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/__preveri.html"):
                podatki = ovoj.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(podatki)))
                self.end_headers()
                self.wfile.write(podatki)
            else:
                super().do_GET()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Streznik, directory=STRAN))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/__preveri.html" % srv.server_address[1]

    profil = tempfile.mkdtemp(prefix="preveri-edge-")
    izhod, dnevnik = os.path.join(profil, "dom.html"), os.path.join(profil, "dnevnik.txt")
    try:
        with open(izhod, "w", encoding="utf-8") as o, open(dnevnik, "w", encoding="utf-8", errors="replace") as e:
            subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run",
                            "--user-data-dir=" + os.path.join(profil, "p"), "--enable-logging=stderr", "--v=0",
                            "--virtual-time-budget=%d" % (2500 * len(seznam) + 10000), "--dump-dom", url],
                           stdout=o, stderr=e, timeout=600)
        dom = open(izhod, encoding="utf-8", errors="replace").read()
        log = open(dnevnik, encoding="utf-8", errors="replace").read()
    finally:
        srv.shutdown()
        shutil.rmtree(profil, ignore_errors=True)

    m = re.search(r"IZID (\[.*\])", dom)
    if not m:
        print("!! preizkus se ni izvedel do konca (brskalnik ni vrnil rezultata)")
        return 1
    izid = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
    napake_js = sorted(set(re.findall(r"(Uncaught [^\n\"]{0,160})", log)))

    tezav = 0
    for r in izid:
        if r["tezave"]:
            tezav += 1
            print("!! %s [%s]: %s" % (r["stran"], r["jezik"], "; ".join(r["tezave"])))
    for n in napake_js:
        tezav += 1
        print("!! JS: %s" % n)
    print("preizkus: %d strani x 2 jezika, %s" % (len(strani), "vse v redu" if not tezav else "%d tezav" % tezav))
    return 1 if tezav else 0


if __name__ == "__main__":
    sys.exit(main())
