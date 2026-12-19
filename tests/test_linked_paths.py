import unittest

from falseok import check_page


class LinkedPathsTests(unittest.TestCase):
    base = 'https://shop.example/shop/'
    body = '<title>Shop</title>' + 'Explore the brass and percussion catalogue. ' * 8
    menu = ''.join(f'<a href="/shop/{x}">Shop</a>' for x in ('drums', 'flutes', 'tubas', 'bells', 'pianos'))
    numbers = ''.join(f'<a href="/shop/{i}">Item</a>' for i in range(120, 130))

    def test_outlying_name(self):
        for leaf, links in [('qzxvktw', self.menu), ('46105837', self.numbers)]:
            with self.subTest(leaf=leaf):
                page = self.body + links
                opts = dict(url=self.base + leaf, final_url=self.base)
                r = check_page(page, **opts)
                self.assertEqual((r.verdict, r.confidence), ('soft_404', 'low'))
                self.assertEqual([x.id for x in r.signals], ['lost-slug'])
                self.assertTrue(check_page(page, **opts, disable_ids=['lost-slug']).ok)
                self.assertTrue(check_page(page, **opts, allow_categories=['soft_404']).ok)
                self.assertTrue(check_page(page + f'<a href="{leaf}">Here</a>', **opts).ok)
                self.assertTrue(check_page(page + leaf, **opts).ok)
                self.assertTrue(check_page(self.body, **opts).ok)
                self.assertTrue(check_page(page).ok)

    def test_controls(self):
        page = self.body + self.menu + self.numbers
        for leaf in ('drumkits', '128', '130', '101998?ref=2', 'qzxVktw', 'facade1234'):
            self.assertTrue(check_page(page, url=self.base + leaf, final_url=self.base).ok)
        other = self.menu.replace('href="/', 'href="https://else.example/')
        self.assertTrue(check_page(self.body + other, url=self.base + 'qzxvktw', final_url=self.base).ok)

    def test_reflected_leaf(self):
        leaf = 'qzxvktw-plmjhs'
        opts = dict(url=self.base + leaf)
        page = self.body.replace('Shop', 'Results for Qzxvktw Plmjhs') + self.menu + '<h1>Qzxvktw Plmjhs</h1>'
        self.assertEqual(check_page(page, **opts).verdict, 'soft_404')
        self.assertTrue(check_page(page + '<p>More about Qzxvktw</p>', **opts).ok)
        self.assertTrue(check_page(page + f'<a href="{leaf}">More</a>', **opts).ok)
        self.assertTrue(check_page(page.replace('Qzxvktw Plmjhs', 'Drums and bells'),
                                   url=self.base + 'drums-and-bells').ok)

    def test_sort_links(self):
        leaf = 'qzxvktwplmjhs'
        page = self.body + self.menu + f'<a href="{leaf}?sort=new">Newest</a><a href="{leaf}#top">Top</a>'
        self.assertEqual(check_page(page, url=self.base + leaf).verdict, 'soft_404')
        self.assertTrue(check_page(page + f'<a href="{leaf}">Here</a>', url=self.base + leaf).ok)

    def test_numeric_replacement(self):
        page = self.body + '<a href="/shop/80">Next</a>'
        self.assertEqual(check_page(page, url=self.base + '8453679', final_url=self.base + '80').verdict, 'soft_404')
        self.assertTrue(check_page(page, url=self.base + '8453679', final_url=self.base + '81').ok)
        self.assertTrue(check_page(page, url=self.base + '8453679', final_url=self.base + '80?item=8453679').ok)
