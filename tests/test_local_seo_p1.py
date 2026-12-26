import base64
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]

PADANG = "/toko-listrik-padang/"
DISTRIBUTOR = "/distributor-alat-listrik-sumbar/"

DUPLICATE_SLUGS = (
    "chint-m365-mcb-3-pole-63a-6ka-chint",
    "chint-m779-mcb-3-pole-63a-6ka-chint",
    "chint-m752-mcb-3-pole-25a-6ka-chint",
    "chint-m775-mcb-3-pole-25a-6ka-chint",
    "chint-m753-mcb-3-pole-40a-6ka-chint",
    "chint-m777-mcb-3-pole-40a-6ka-chint",
    "chint-m760-mcb-3-pole-32a-6ka-chint",
    "chint-m776-mcb-3-pole-32a-6ka-chint",
)


def _search(pattern: str, text: str, flags: int = 0):
    match = re.search(pattern, text, flags)
    if match is None:
        raise AssertionError(f"pattern not found: {pattern}")
    return match


def _text(html: str) -> str:
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()


class LocalSeoRegressionTests(unittest.TestCase):
    """Regression cover for the approved P1/P2 local SEO changes."""

    @classmethod
    def setUpClass(cls):
        cls._temp = tempfile.TemporaryDirectory()
        build_root = Path(cls._temp.name)
        shutil.copy2(ROOT / "build.py", build_root / "build.py")
        os.symlink(ROOT / "source", build_root / "source", target_is_directory=True)
        cls.base = "https://example.test"
        env = os.environ.copy()
        env["SITE_URL"] = cls.base
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        result = subprocess.run(
            [sys.executable, str(build_root / "build.py")],
            cwd=build_root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        cls.dist = build_root / "dist"
        cls.pages = sorted(cls.dist.rglob("index.html"))

    @classmethod
    def tearDownClass(cls):
        cls._temp.cleanup()

    def _page(self, route: str) -> str:
        rel = route.strip("/")
        path = self.dist / rel / "index.html" if rel else self.dist / "index.html"
        return path.read_text(encoding="utf-8")

    def test_buyer_discovery(self):
        home = self._page('/')
        title = 'Toko Listrik Padang | Jual Alat Listrik &amp; Kabel - Pratama Sukses Mandiri'
        self.assertTrue(f'<title>{title}</title>' in home)
        for key in ('og:title', 'twitter:title'):
            self.assertTrue(f'{key}" content="{title}"' in home)
        intro = home.split('</h1>', 1)[1].split('</p>', 1)[0]
        self.assertIn('/toko-listrik-padang/', intro)
        procurement = self._page('/distributor-alat-listrik-sumbar/').split('procurement-section')[1].split('</section>')[0]
        for slug in ('kabel-listrik', 'lampu-pencahayaan', 'proteksi-panel-listrik', 'saklar-stop-kontak'):
            route = f'/kategori/{slug}/'
            self.assertIn(route, intro)
            page = self._page(route)
            lead, listing = page.split('</h1>', 1)[1].split('</p>', 1)
            links = re.findall(r'href="(/produk/[^/]+/)"', lead)
            self.assertTrue(links, slug)
            for link in links:
                self.assertTrue(link in listing and link in procurement, link)
                self._page(link)

    def test_home_category_cards_have_separate_canonical_and_inquiry_links(self):
        html = self._page("/")
        self.assertIn('/assets/human-touch.css?v=pratama-category-links-1', html)
        grid = _search(r'<div class="category-grid">(.*?)</div></div></section>', html, re.S).group(1)
        cards = re.findall(r'<a class="category-card" href="([^"]+)">(.*?)</a>\s*<a class="category-inquiry" href="([^"]+)">([^<]+)</a>', grid, re.S)
        expected = {
            "lampu-pencahayaan": "Lampu & Pencahayaan", "saklar-stop-kontak": "Saklar & Stop Kontak",
            "kabel-listrik": "Kabel & Kawat", "proteksi-panel-listrik": "Proteksi Listrik",
            "aksesoris-instalasi-listrik": "Aksesoris Instalasi", "extension-steker-adaptor": "Extension & Steker",
            "kipas-ventilasi": "Kipas & Ventilasi", "kontrol-otomasi": "Kontrol & Otomasi",
        }
        self.assertEqual(len(cards), len(expected))
        seen = set()
        for href, body, inquiry, label in cards:
            slug = href.removeprefix('/kategori/').removesuffix('/')
            self.assertIn(slug, expected)
            seen.add(slug)
            self.assertIn("Lihat produk", body)
            self.assertIn("Tanya", label)
            self.assertIn(f'<link rel="canonical" href="{self.base}{href}">', self._page(href))
            parsed = urlparse(inquiry)
            self.assertEqual(parsed.netloc, 'wa.me')
            self.assertEqual(parsed.path, '/62811666027')
            self.assertEqual(parse_qs(parsed.query)['text'], [f'Halo Pratama, saya ingin menanyakan kategori {expected[slug]}.'])
        self.assertEqual(seen, set(expected))

    def test_all_category_pages_offer_distinct_buyer_guidance(self):
        guidance = {
            'lampu-pencahayaan': 'daya dan warna cahaya', 'kabel-listrik': 'jenis, ukuran dan panjang',
            'saklar-stop-kontak': 'jenis pemasangan dan jumlah titik', 'proteksi-panel-listrik': 'jumlah pole dan arus',
            'aksesoris-instalasi-listrik': 'jenis dan ukuran kabel', 'extension-steker-adaptor': 'jumlah lubang dan panjang kabel',
            'kipas-ventilasi': 'jenis dan ukuran kipas', 'kontrol-otomasi': 'jenis komponen dan kebutuhan kontrol',
            'peralatan-rumah-tangga': 'jenis dan model produk',
        }
        for slug, advice in guidance.items():
            html = self._page(f'/kategori/{slug}/')
            main = _search(r'<main.*?</main>', html, re.S).group(0)
            self.assertIn(advice, main, slug)
            self.assertIn('Tanyakan harga dan ketersediaan lewat WhatsApp', main)
            self.assertNotIn('class="product-visual"', main)

    def test_local_category_examples_and_inquiry_match_catalog(self):
        html = self._page(PADANG)
        block = _search(r'<section class="section commercial-section local-categories">(.*?)</section>', html, re.S).group(1)
        nav = _search(r'<nav aria-label="Kategori produk">(.*?)</nav>', block, re.S).group(1)
        links = re.findall(r'<a href="(/kategori/[^/]+/)">(.*?)</a>', nav, re.S)
        self.assertEqual(len(links), 9)
        self.assertEqual(len({href for href, _ in links}), 9)
        records = json.loads(gzip.decompress(base64.b64decode(
            (ROOT / 'source/payload/products.gz.b64').read_text().strip()
        )))
        examples = {
            'lampu-pencahayaan': ('lampu LED', 'downlight', 'lampu sorot'),
            'kabel-listrik': ('NYA', 'NYM', 'NYY'),
            'proteksi-panel-listrik': ('MCB', 'MCCB', 'box MCB'),
        }
        by_route = dict(links)
        for slug, terms in examples.items():
            label = _text(by_route[f'/kategori/{slug}/']).lower()
            for term in terms:
                self.assertIn(term.lower(), label)
                self.assertTrue(any(term.lower() in p['name'].lower() and p['categorySlug'] == slug for p in records), (slug, term))
        self.assertIn('harga dan ketersediaan', _text(html).lower())
        ctas = re.findall(r'<a class="(?:btn btn-secondary|text-link)" href="([^"]+)">Tanya(?:kan)? [Pp]roduk via WhatsApp</a>', html)
        self.assertEqual(len(ctas), 2)
        for href in ctas:
            parsed = urlparse(href)
            self.assertEqual((parsed.netloc, parsed.path), ('wa.me', '/62811666027'))
            message = parse_qs(parsed.query)['text'][0]
            self.assertIn('Produk atau SKU:', message)
            self.assertIn('Jumlah:', message)
            self.assertIn('harga dan ketersediaan', message)
            self.assertNotIn('kebutuhan rumah', message.lower())

    def test_local_shopping_guidance_has_contextual_category_links(self):
        html = self._page(PADANG)
        block = _search(r'<section class="section commercial-section local-shopping-guide">(.*?)</section>', html, re.S).group(1)
        for route, terms in {
            '/kategori/kabel-listrik/': ('kabel', 'jenis', 'ukuran', 'panjang'),
            '/kategori/saklar-stop-kontak/': ('saklar', 'stop kontak', 'pemasangan', 'titik'),
            '/kategori/extension-steker-adaptor/': ('steker', 'lubang', 'panjang kabel'),
        }.items():
            self.assertIn(f'href="{route}"', block)
            self.assertTrue((self.dist / route.strip('/') / 'index.html').is_file())
            for term in terms:
                self.assertIn(term, _text(block).lower())
        self.assertIn('teknisi listrik', _text(block).lower())

    def test_multicord_metadata_and_exact_catalog_links(self):
        route = '/kategori/extension-steker-adaptor/'
        html = self._page(route)
        self.assertIn('multicord', _search(r'<title>(.*?)</title>', html, re.S).group(1).lower())
        self.assertIn('multicord', _search(r'<meta name="description" content="([^"]+)"', html).group(1).lower())
        block = _search(r'<section class="section commercial-section multicord-guide">(.*?)</section>', html, re.S).group(1)
        expected = {
            'multicord-5-lbg-3m-va5205e-visalux',
            'multicord-5-lbg-2m-vek5205e-mozart-visalux',
            'multicord-neutron-3lb-vek5203e-2m-visalux',
            'multicord-5lb-2m-supreme-vek5205e-sup-p10a-visalux',
        }
        links = re.findall(r'href="/produk/([^/]+)/"', block)
        self.assertEqual(len(links), 4)
        self.assertEqual(set(links), expected)
        products = json.loads(gzip.decompress(base64.b64decode((ROOT / 'source/payload/products.gz.b64').read_text().strip())))
        records = {p['slug']: p for p in products}
        for slug in expected:
            self.assertIn(slug, records)
            self.assertIn(records[slug]['name'], block)
            self.assertTrue((self.dist / 'produk' / slug / 'index.html').is_file())
        self.assertIn('ketersediaan', _text(block).lower())
        self.assertNotIn('<img', block)

    def test_footer_links_to_local_page_without_touching_main_navigation(self):
        for page in self.pages:
            html = page.read_text(encoding="utf-8")
            footer = _search(r"<footer.*?</footer>", html, re.S)
            self.assertIsNotNone(footer, page)
            self.assertEqual(
                footer.group(0).count(f'href="{PADANG}"'),
                1,
                f"footer must link to the local landing page once: {page}",
            )
            nav = _search(r'<nav class="nav".*?</nav>', html, re.S)
            self.assertIsNotNone(nav, page)
            self.assertNotIn(
                PADANG,
                nav.group(0),
                f"local landing page must not be added to the main navigation: {page}",
            )

    def test_every_page_has_absolute_open_graph_image(self):
        asset = self.dist / "assets" / "psm-og-cover.png"
        self.assertTrue(asset.is_file())
        self.assertGreater(asset.stat().st_size, 5000)
        expected = self.base + "/assets/psm-og-cover.png"
        for page in self.pages:
            html = page.read_text(encoding="utf-8")
            images = re.findall(r'<meta property="og:image" content="([^"]+)"', html)
            self.assertEqual(images, [expected], page)
            self.assertIn('<meta property="og:image:width" content="1200">', html)
            self.assertIn('<meta property="og:image:height" content="630">', html)
            self.assertIn('<meta name="twitter:image" content="' + expected + '">', html)

    def test_local_landing_page_structure(self):
        html = self._page(PADANG)
        self.assertIn(
            "<title>Toko Listrik Padang untuk Rumah, Toko, dan Proyek | Pratama</title>",
            html,
        )
        headings = re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S)
        self.assertEqual(len(headings), 1)
        self.assertEqual(
            _text(headings[0]),
            "Toko listrik di Padang untuk rumah, toko, dan proyek.",
        )
        self.assertIn(f'<link rel="canonical" href="{self.base}{PADANG}">', html)
        categories = set(re.findall(r'href="(/kategori/[a-z0-9-]+/)"', html))
        self.assertGreaterEqual(len(categories), 9, categories)
        brands = set(re.findall(r'href="(/brand/[a-z0-9-]+/)"', html))
        self.assertGreaterEqual(len(brands), 8, brands)
        self.assertIn("Jl. Ujung Belakang Olo No. 14e", html)
        self.assertIn("Senin–Jumat 09.00–18.00", html)
        self.assertIn("HardwareStore", html)
        self.assertIn('"@id":"https://pratamasuksesmandiri.com/#business"', html)
        self.assertGreaterEqual(len(_text(_search(r"<main.*?</main>", html, re.S).group(0)).split()), 250)

    def test_category_pages_carry_contextual_local_link(self):
        category_pages = sorted(self.dist.glob("kategori/*/index.html"))
        self.assertEqual(len(category_pages), 9)
        for page in category_pages:
            html = page.read_text(encoding="utf-8")
            self.assertEqual(
                html.count(f'href="{PADANG}"'),
                2,
                f"expected footer link + contextual link on {page}",
            )
            self.assertIn("untuk kebutuhan di Padang", html)

    def test_local_purchase_intent_metadata_on_all_category_pages(self):
        pages = sorted(self.dist.glob("kategori/*/index.html"))
        self.assertEqual(len(pages), 9)
        titles = set()
        for page in pages:
            html = page.read_text(encoding="utf-8")
            title = _search(r"<title>(.*?)</title>", html, re.S).group(1)
            description = _search(r'<meta name="description" content="([^"]*)"', html).group(1)
            self.assertIn("Jual ", title)
            self.assertIn("Padang", title)
            self.assertIn("Padang", description)
            self.assertIn("ketersediaan", description)
            self.assertIn(f'{self.base}/kategori/{page.parent.name}/', html)
            titles.add(title)
        self.assertEqual(len(titles), 9)
        self.assertIn("menjual alat listrik di Padang", self._page(PADANG))

    def test_category_copy_uses_catalog_terms_without_promising_stock(self):
        expected = {
            "kabel-listrik": ("NYA", "NYM", "NYY"),
            "lampu-pencahayaan": ("LED", "downlight", "lampu sorot"),
        }
        for slug, terms in expected.items():
            html = self._page(f"/kategori/{slug}/")
            desc = _search(r'<meta name="description" content="([^"]*)"', html).group(1)
            main = _search(r"<main.*?</main>", html, re.S).group(0)
            for term in terms:
                self.assertIn(term, desc)
                self.assertIn(term, main)
        for page in self.dist.glob("kategori/*/index.html"):
            html = page.read_text(encoding="utf-8")
            self.assertNotIn("Kategori ini tersedia di toko", html)
            self.assertIn("Tanyakan harga dan ketersediaan lewat WhatsApp", html)

    def test_related_products_remain_in_same_catalog_group(self):
        products = json.loads(gzip.decompress(base64.b64decode(
            (ROOT / "source/payload/products.gz.b64").read_text().strip()
        )))
        by_slug = {p["slug"]: p for p in products}
        for slug, product in by_slug.items():
            html = self._page(f"/produk/{slug}/")
            section = re.search(r'<section class="section"><div class="container"><div class="section-head"><div><span class="eyebrow">PRODUK TERKAIT</span>.*?</section>', html, re.S)
            if not section:
                continue
            self.assertIn("Produk dalam kategori yang sama.", section.group(0))
            targets = set(re.findall(r'href="/produk/([^/]+)/"', section.group(0)))
            self.assertTrue(targets, slug)
            self.assertLessEqual(len(targets), 4, slug)
            for target in targets:
                self.assertNotEqual(slug, target)
                self.assertIn(target, by_slug)
                self.assertEqual(product["categorySlug"], by_slug[target]["categorySlug"])
                self.assertEqual(product["subcategory"], by_slug[target]["subcategory"])

    def test_product_details_use_current_information_guidance(self):
        pages = sorted(self.dist.glob("produk/*/index.html"))
        self.assertTrue(pages)
        for page in pages:
            html = page.read_text(encoding="utf-8")
            self.assertNotIn("sebelum peluncuran produksi", html, page)
            self.assertIn("Untuk memastikan spesifikasi, varian, harga, dan ketersediaan produk", html, page)
            self.assertIn("Tanya spesifikasi", html, page)
            self.assertIn("https://wa.me/62811666027", html, page)

    def test_local_page_does_not_promise_unverified_delivery(self):
        html = self._page(PADANG)
        main = _text(_search(r"<main.*?</main>", html, re.S).group(0)).casefold()
        for phrase in (
            "pengiriman diatur",
            "barang bisa dikirim",
            "dikirim ke",
            "gratis kirim",
            "ongkos kirim",
            "ongkir",
        ):
            self.assertNotIn(phrase, main)
        self.assertIn("dapat diambil di toko", main)

    def test_distributor_page_targets_regional_distributor_intent(self):
        html = self._page(DISTRIBUTOR)
        title = _search(r"<title>(.*?)</title>", html, re.S).group(1)
        self.assertIn("Distributor Alat Listrik Sumatera Barat", title)
        h1 = _text(re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.S)[0])
        self.assertTrue(h1.lower().startswith("distributor alat listrik"), h1)
        self.assertIn(f'<link rel="canonical" href="{self.base}{DISTRIBUTOR}">', html)
        main = _text(_search(r"<main.*?</main>", html, re.S).group(0))
        self.assertLessEqual(main.lower().count("distributor"), 6, "avoid keyword stuffing")

    def test_duplicate_product_metadata_is_disambiguated(self):
        products = json.loads(
            gzip.decompress(
                base64.b64decode((ROOT / "source/payload/products.gz.b64").read_text().strip())
            )
        )
        by_slug = {p["slug"]: p for p in products}
        titles, descriptions = [], []
        for slug in DUPLICATE_SLUGS:
            html = (self.dist / "produk" / slug / "index.html").read_text(encoding="utf-8")
            title = _search(r"<title>(.*?)</title>", html, re.S).group(1)
            description = _search('<meta name="description" content="([^"]*)"', html).group(1)
            self.assertIn(by_slug[slug]["sku"], title, slug)
            self.assertIn(by_slug[slug]["sku"], description, slug)
            titles.append(title)
            descriptions.append(description)
        self.assertEqual(len(set(titles)), len(DUPLICATE_SLUGS))
        self.assertEqual(len(set(descriptions)), len(DUPLICATE_SLUGS))


if __name__ == "__main__":
    unittest.main()
