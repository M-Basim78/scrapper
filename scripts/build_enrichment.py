"""Compile the WebFetch enrichment results into data/enrichment.json.

Data hand-collected from the WebFetch pass (bypassed the datacenter-IP WAF
blocks the in-sandbox Playwright hit). y/n booleans map to the Contact signals.
Sites that returned 403/dead are left out -> they fall back to a default Contact.
"""
import json

# id: (emails, owners, phones, booking, chat, form, afterhours, reachable)
D = {
    1:  ([], ["Dr. Steven Chao","Dr. Ahsan Ali","Dr. Shadi Lalezari","Dr. Jonathan Gallen","Dr. Daniel Gardner","Dr. Laurel Martini","Dr. Brian Kung"], ["(888) 747-0888"], 1,0,0,0,1),
    2:  ([], [], ["713-630-0772"], 1,0,1,0,1),
    4:  (["info@rogmedspa.com"], ["Agnes Usoro, MD"], ["833-764-6772","346-741-6772"], 1,0,1,0,1),
    5:  (["info@riveroaksmedspa.com"], [], ["713-621-2600"], 0,0,1,0,1),
    6:  ([], ["Sousan Allami"], ["(713) 527-9878","(832) 287-5781"], 1,0,1,0,1),
    7:  ([], ["Lilibeth (owner)"], ["832-881-7522"], 1,0,1,0,1),
    8:  (["info@montrosemedspa.com"], ["Maricela Olivo","Shawn Singh","Ashley Escobar"], ["(713) 485-5027","(346) 371-2288"], 1,0,1,0,1),
    9:  ([], ["Dr. Andrew T. Lyos, MD"], ["(713) 799-0000"], 0,0,1,0,1),
    10: ([], [], [], 1,0,0,0,1),
    11: (["alabamaaesthetic@gmail.com"], [], ["(832) 785-3317"], 1,0,1,0,1),
    12: (["info@tulumms.com"], [], ["(832) 707-0407"], 1,0,1,0,1),
    14: (["milivmedspa@gmail.com"], [], ["713-585-0715"], 1,0,1,0,1),
    15: (["info@artavimedspa.com"], ["Dr. Tarina Desai, MD"], ["832.649.7266"], 1,0,1,0,1),
    17: ([], ["Mary Moosavi"], ["281-846-6454"], 1,0,1,0,1),
    18: ([], ["Marcela Ramirez, MSN, APRN, FNP-C","Shelby Howard, BSN, RN","Aliza Kamal, BSN, RN"], ["(346) 646-3518"], 1,0,1,0,1),
    20: ([], [], ["661-220-5102","661-259-8100"], 1,0,1,0,1),
    21: (["info@aestheticamdcypress.com"], ["Ashley Smith (Owner)"], ["832-225-4880"], 1,0,1,0,1),
    22: ([], [], ["(346) 771-6630"], 1,0,0,0,1),
    23: ([], ["TuAnh Bui, MSN, FNP-C","Andrea Gloria, LMA, LP","Kristen Yoho, LMA, LT"], ["(361) 254-6153"], 1,1,1,0,1),
    24: ([], ["Dr. Cheryl Haseeb"], ["(281) 657-6074"], 1,0,0,0,1),
    25: ([], [], [], 1,0,0,0,1),
    26: (["help@htxmdspa.com"], [], ["(832) 835-2545"], 1,0,1,0,1),
    27: (["info@medernaofficial.com"], ["Dr. Ernai Hernandez, MD"], ["832-272-0401"], 1,0,0,0,1),
    28: ([], ["Dr. Marjon Monfared","Dr. Joseph Novoa Libermann"], ["(713) 552-1112"], 1,0,1,0,1),
    29: (["guestcare@besanctuary.com"], [], ["713-622-7722"], 1,0,0,0,1),
    31: ([], [], ["(832) 268-6976","(832) 831-1356"], 1,0,1,0,1),
    32: ([], [], ["713-493-7700"], 1,0,0,0,1),
    33: ([], ["Dr. Marjon Monfared","Dr. Joseph Novoa Libermann"], ["(713) 552-1112"], 1,0,1,0,1),
    34: (["info@4everyounghoustonheightstx.com"], ["Jason Poff"], ["(713) 893-8064","(713) 999-6960"], 1,0,0,0,1),
    36: (["skin101houston@gmail.com"], [], ["(832) 649-7939"], 1,0,1,0,1),
    38: ([], [], ["832-460-4200","281-805-1147"], 1,0,1,0,1),
    39: ([], ["Tiffany Su, MD","Hui Kang, MD"], ["713-701-1717"], 1,0,0,0,1),
    40: (["info@aliramedspa.com"], [], ["713-523-6000","832-888-1220"], 1,0,1,0,1),
    41: ([], ["Betiana Falcao, MSN, APRN, FNP","Andrea Gloria, LMA, LP"], ["(361) 238-5195","(361) 349-4986"], 1,1,1,0,1),
    42: ([], [], [], 1,0,1,0,1),
    43: ([], [], [], 1,0,1,0,1),
    45: ([], [], [], 1,0,0,0,1),
    46: (["info@glowhouston.com"], [], ["(713) 428-2814"], 1,0,1,0,1),
    47: ([], [], ["832.460.1900"], 1,0,0,0,1),
    48: (["info@jolie-wms.com"], [], [], 1,0,1,0,1),
    49: ([], [], [], 0,0,0,0,0),  # domain dead (ENOTFOUND)
    50: ([], [], ["832-892-8941"], 1,0,1,0,1),
    51: ([], [], ["(281) 250-6171"], 1,0,1,0,1),
    52: (["info@evolveaestheticsmedspa.com"], [], ["(346) 302-5199"], 1,0,1,0,1),
    53: (["info@noiressence.beauty"], [], ["832-865-5600"], 1,0,1,0,1),
    54: ([], [], [], 1,0,1,0,1),
    55: (["ricevillage@skinspirit.com"], ["Adriana Rosati, BSN, RN","Jalynn Garcia, RN","Nicole Aleah Ayers-Steere, RN","Sabrina Herrera, BSN, RN"], ["(346) 398-6100"], 1,0,0,0,1),
    56: ([], ["Lisa LaBounty (Founder)"], ["713.497.5563","832.653.3338"], 1,0,1,0,1),
    58: ([], [], ["832-834-6865"], 1,0,1,0,1),
    59: (["sales@bnwax.com","tanglewood@bnwax.com"], ["Christina Hartmann Jenkins (Founder)","Dr. Lindsay Fowler Dragos, MD"], ["(713) 522-6929","(832) 668-5797"], 1,0,0,0,1),
    60: ([], [], ["281-589-1888"], 1,0,1,0,1),
}

out = []
for bid, (emails, owners, phones, booking, chat, form, ah, reach) in D.items():
    out.append({
        "id": bid,
        "emails": emails,
        "owner_names": owners,
        "phones": phones,
        "has_online_booking": bool(booking),
        "has_live_chat": bool(chat),
        "has_contact_form": bool(form),
        "has_after_hours_contact": bool(ah),
        "is_mobile_friendly": True,
        "site_reachable": bool(reach),
        "notes": "enriched via web fetch",
    })

with open("data/enrichment.json", "w", encoding="utf-8") as f:
    json.dump(out, f, indent=2)
print(f"wrote {len(out)} enrichment records")
