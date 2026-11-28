"""Invented emails for testing without a real mailbox: python -m amail seed"""
import sqlite3

ME = "adam@example.com"

# (id, reply_to_id, from_name, from_addr, date, subject, body, attachments)
EMAILS = [
    (1, None, "Adam", ME, "2026-10-02", "wifi na chalupě",
     "Ahoj Jano,\n\nmůžeš mi prosím poslat heslo na wifi na chalupě? Jedeme tam o víkendu s dětmi.\n\nDíky, Adam", ""),
    (2, 1, "Jana Nováková", "jana.novakova@example.com", "2026-10-02", "Re: wifi na chalupě",
     "xK9#qP2vL", ""),
    (3, None, "ČEZ Prodej", "noreply@cez.example", "2026-10-05", "Vyúčtování elektřiny 2026",
     "Vážený zákazníku,\n\nv příloze zasíláme roční vyúčtování elektřiny za odběrné místo Javorová 14, Olomouc. "
     "Nedoplatek činí 3 482 Kč a je splatný do 20. 10. 2026. Variabilní symbol: 7730048812.\n\nS pozdravem\nČEZ Prodej",
     "vyuctovani_2026.pdf"),
    (4, None, "Petr Svoboda", "petr.svoboda@example.com", "2026-10-08", "Termín schůzky k rekonstrukci",
     "Ahoj Adame,\n\nnavrhuju sejít se kvůli rekonstrukci koupelny ve čtvrtek 15. 10. v 17:00 u vás v bytě. "
     "Vezmu s sebou vzorky obkladů a rozpočet.\n\nPetr", ""),
    (5, 4, "Adam", ME, "2026-10-08", "Re: Termín schůzky k rekonstrukci",
     "Čtvrtek se mi nehodí, mám služebku. Šlo by pondělí 19. 10. ve stejný čas?", ""),
    (6, 5, "Petr Svoboda", "petr.svoboda@example.com", "2026-10-09", "Re: Termín schůzky k rekonstrukci",
     "Jasně, pondělí 19. 10. v 17:00 platí. Potvrzuju.", ""),
    (7, None, "Booking.com", "noreply@booking.example", "2026-10-11", "Your booking is confirmed: Hotel Am Stephansplatz, Vienna",
     "Thanks, Adam! Your booking in Vienna is confirmed.\n\nHotel Am Stephansplatz\nCheck-in: Friday 4 December 2026\n"
     "Check-out: Sunday 6 December 2026\n2 adults, 1 double room, breakfast included\nTotal price: EUR 412\n"
     "Confirmation number: 4821.337.905\nFree cancellation until 1 December 2026.", ""),
    (8, None, "Ryanair", "itinerary@ryanair.example", "2026-10-11", "Your trip itinerary - Prague to London Stansted",
     "Booking reference: K7QM2P\n\nFlight FR 8407\nPrague (PRG) to London Stansted (STN)\nDeparture: 12 Feb 2027 06:25\n"
     "Passenger: Mr Adam Vesely\n1 small bag included. Check in online from 24 hours before departure.", "itinerary.pdf"),
    (9, None, "Mgr. Eva Dvořáková", "dvorakova@zs-javorova.example", "2026-10-13", "Třídní schůzky 5.B",
     "Vážení rodiče,\n\ntřídní schůzky 5.B se konají v úterý 10. 11. 2026 od 16:30 v učebně č. 12. "
     "Probereme pololetní hodnocení a lyžařský výcvik v lednu. Prosím o potvrzení účasti.\n\nS pozdravem\nEva Dvořáková",
     ""),
    (10, None, "Alza.cz", "info@alza.example", "2026-10-14", "Potvrzení objednávky č. 518273649",
     "Dobrý den,\n\nděkujeme za objednávku č. 518273649.\n\n1x Robotický vysavač Roborock S8 – 12 990 Kč\n"
     "Doprava: AlzaBox Olomouc, Javorová\nCelkem: 12 990 Kč, zaplaceno kartou.\n\nO připravení zásilky vás budeme informovat.",
     "faktura_518273649.pdf"),
    (11, None, "Martin Horák", "martin.horak@acme.example", "2026-10-16", "Job offer - Senior Backend Engineer at Acme",
     "Hi Adam,\n\nit was great talking to you last week. We would like to offer you the Senior Backend Engineer position "
     "at Acme. The offer is 135 000 CZK gross per month, 25 days of holiday and a start date of 1 January 2027. "
     "The contract draft is attached. Please let us know by 30 October.\n\nBest,\nMartin", "Acme_offer_Vesely.pdf"),
    (12, None, "GitHub", "noreply@github.example", "2026-10-17", "[GitHub] Please verify your device",
     "Hey avesely!\n\nA sign in attempt requires further verification because we did not recognize your device.\n"
     "Verification code: 482913\n\nIf you did not attempt to sign in, your password may be compromised.", ""),
    (13, None, "Máma", "marie.vesela@example.com", "2026-10-18", "Recept na svíčkovou",
     "Ahoj Adámku,\n\nposílám ten recept na svíčkovou, jak jsi chtěl. Hovězí zadní 1 kg, kořenová zelenina (mrkev, celer, "
     "petržel), cibule, smetana ke šlehání, nové koření, bobkový list, citron. Maso den předem naložit. "
     "Péct přikryté asi 2 hodiny na 160 stupňů.\n\nPřijeďte v neděli na oběd!\nMáma", ""),
    (14, None, "MUDr. Tomáš Beneš", "ordinace@zubar-benes.example", "2026-10-20", "Připomenutí preventivní prohlídky",
     "Dobrý den,\n\npřipomínáme Vám termín preventivní zubní prohlídky ve středu 4. 11. 2026 v 8:15. "
     "Pokud se nemůžete dostavit, omluvte se prosím nejpozději den předem na tel. 585 000 111.", ""),
    (15, None, "Lucie Malá", "lucie.mala@example.com", "2026-10-21", "Podklady k daňovému přiznání",
     "Dobrý den, pane Veselý,\n\npro zpracování daňového přiznání za rok 2026 budu potřebovat: potvrzení o zdanitelných "
     "příjmech od zaměstnavatele, potvrzení o zaplacených úrocích z hypotéky a potvrzení o darech. "
     "Pošlete mi je prosím do konce února.\n\nLucie Malá, účetní", ""),
    (16, None, "Komerční banka", "info@kb.example", "2026-10-22", "Změna úrokové sazby hypotéky",
     "Vážený kliente,\n\ndne 31. 1. 2027 končí fixace úrokové sazby u Vaší hypotéky č. 1002003004. "
     "Nabízíme Vám novou sazbu 4,39 % p.a. s fixací na 5 let. Nabídku je třeba přijmout do 15. 12. 2026 "
     "v internetovém bankovnictví nebo na pobočce.", "nabidka_fixace.pdf"),
    (17, None, "Tom Baker", "tom.baker@example.com", "2026-10-24", "Photos from the hiking trip",
     "Hey Adam,\n\nfinally uploaded the photos from our Tatras hike in September. The one of you on Rysy summit "
     "turned out great. Link to the album is in the attached file. We should plan the Dolomites for next summer!\n\nTom",
     "album_link.txt"),
    (18, None, "Adam", ME, "2026-10-26", "Výpověď nájemní smlouvy - garáž",
     "Dobrý den, pane Procházko,\n\ntímto vypovídám nájemní smlouvu na garážové stání č. 7 v ulici Javorová "
     "k 31. 12. 2026. Podepsanou výpověď posílám v příloze, originál zašlu poštou.\n\nS pozdravem\nAdam Veselý",
     "vypoved_garaz.pdf"),
    (19, None, "Česká pošta", "notifikace@cpost.example", "2026-10-27", "Zásilka je připravena k vyzvednutí",
     "Vaše zásilka RR123456789CZ je uložena na pobočce Olomouc 2, Nádražní 7. Vyzvednout ji můžete do 10. 11. 2026. "
     "Kód pro vyzvednutí: 7731.", ""),
    (20, None, "Anna Veselá", "anna.vesela@example.com", "2026-10-29", "Dárek pro tátu k šedesátinám",
     "Ahoj brácho,\n\ntáta má 14. 11. šedesátiny. Napadlo mě koupit mu společně víkend v lázních Luhačovice, "
     "vyšlo by to asi na 9 000 Kč, tedy 4 500 na každého. Co ty na to? Dej vědět do neděle, ať to stihnu objednat.\n\nAnička",
     ""),
]


def seed(con: sqlite3.Connection) -> int:
    added = 0
    for n, reply_to, name, addr, day, subject, body, attachments in EMAILS:
        cur = con.execute(
            """INSERT OR IGNORE INTO emails (message_id, in_reply_to, from_name, from_addr, to_addrs,
                                             date, subject, body, attachments)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                f"<mock-{n}@amail.test>",
                f"<mock-{reply_to}@amail.test>" if reply_to else None,
                name, addr,
                ME if addr != ME else "someone@example.com",
                f"{day}T09:00:00+00:00",
                subject, body, attachments,
            ),
        )
        added += cur.rowcount
    con.commit()
    return added
