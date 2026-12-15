"""To'lov provayderi qatlami.

MVP'da faqat TestProvider ishlaydi: haqiqiy pul yechilmaydi, to'lov "escrow"da
(platforma hisobida ushlab turilgan) deb belgilanadi.

Haqiqiy to'lovga o'tishda shu interfeysni (charge / refund) litsenziyali
provayder (Click, Payme, Uzum Bank va h.k.) bilan almashtiring. Escrow modeli
uchun to'lov tashkiloti bilan alohida shartnoma va huquqiy maslahat kerak.
"""
import secrets


class TestProvider:
    name = "test"

    def charge(self, amount, order_code):
        if amount <= 0:
            raise ValueError("Summa noto'g'ri")
        return "TEST-%s" % secrets.token_hex(5).upper()

    def refund(self, pay_ref, amount):
        return "TESTREF-%s" % secrets.token_hex(5).upper()


def get_provider():
    return TestProvider()
