"""
Bot Vinted -> Discord (iPhone 11 a 14, max 150 EUR)

Version GitHub Actions : un passage par lancement, webhook dans le secret WEBHOOK_URL
"""
import json
import os
import re
import sys
import time

import requests

WEBHOOK_URL = os.environ["WEBHOOK_URL"]  # fourni par GitHub (secret)
BASE = "https://www.vinted.fr"
INTERVALLE = 60  # secondes entre deux verifications (ne descends pas trop bas)
PRIX_MAX = 150
FICHIER_VUS = "annonces_vues.json"

# Recherches : une par modele pour des resultats plus propres
RECHERCHES = ["iphone 11", "iphone 12", "iphone 12 mini", "iphone 12 pro", "iphone 13", "iphone 14"]

# Modeles acceptes (regex sur le titre)
MODELES_OK = re.compile(r"iphone\s*(11|12|13|14)", re.I)

# Annonces a eviter : casses, bloques, pieces, accessoires...
MOTS_EXCLUS = [
    "icloud", "bloqué", "bloque", "verrouillé", "verrouille", "blacklist",
    "coque", "étui", "etui", "chargeur", "câble", "cable",
    "boîte vide", "boite vide", "vitre", "protection", "factice", "dummy",
    "recherche", "cherche", "échange", "echange",
]

# Mots qui indiquent un telephone casse (les annonces restent envoyees, avec une etiquette)
MOTS_CASSE = [
    "cassé", "casse", "fissuré", "fissure", "hs", "pour pièces", "pour pieces",
    "ne s'allume", "ne fonctionne", "défectueux", "defectueux", "à réparer",
    "a reparer", "écran cassé", "ecran casse", "vitre arrière", "face arrière",
]

# Les modeles "pro max", "plus" etc. sont exclus car hors de ta liste
MODELES_EXCLUS = re.compile(r"pro\s*max|plus|\bse\b|\bxr\b|\bxs\b|\b15\b", re.I)


def charger_vus():
    if os.path.exists(FICHIER_VUS):
        with open(FICHIER_VUS) as f:
            return set(json.load(f))
    return set()


def sauver_vus(vus):
    with open(FICHIER_VUS, "w") as f:
        json.dump(list(vus)[-5000:], f)


def nouvelle_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "fr-FR,fr;q=0.9",
    })
    s.get(BASE, timeout=15)  # recupere les cookies de session
    return s


def prix_en_float(item):
    p = item.get("price")
    if isinstance(p, dict):
        p = p.get("amount")
    try:
        return float(p)
    except (TypeError, ValueError):
        return None


def est_interessante(item):
    titre = (item.get("title") or "").lower()
    desc = (item.get("description") or "").lower()
    texte = f"{titre} {desc}"

    prix = prix_en_float(item)
    if prix is None or prix > PRIX_MAX:
        return False
    if not MODELES_OK.search(titre):
        return False
    if MODELES_EXCLUS.search(titre):
        return False
    if any(m in texte for m in MOTS_EXCLUS):
        return False
    return True


def chercher(session, mot_cle):
    params = {
        "search_text": mot_cle,
        "price_to": PRIX_MAX,
        "order": "newest_first",
        "per_page": 20,
        "catalog_ids": "3661",  # categorie Smartphones (a verifier/ajuster si besoin)
    }
    r = session.get(f"{BASE}/api/v2/catalog/items", params=params, timeout=15)
    print(f"[{mot_cle}] code HTTP : {r.status_code}")
    if r.status_code in (401, 403):
        print("Reponse de Vinted :", r.text[:200].replace("\n", " "))
        raise PermissionError("Session expiree ou bloquee")
    r.raise_for_status()
    items = r.json().get("items", [])
    print(f"[{mot_cle}] {len(items)} annonces recues")
    return items


def envoyer_discord(item):
    prix = prix_en_float(item)
    photo = (item.get("photo") or {}).get("url")
    texte = f"{item.get('title', '')} {item.get('description', '')}".lower()
    casse = any(m in texte for m in MOTS_CASSE)
    embed = {
        "title": ("🔧 [CASSÉ ?] " if casse else "") + item.get("title", "Annonce"),
        "url": item.get("url") or f"{BASE}/items/{item['id']}",
        "description": (
            f"💶 **{prix:.0f} €**\n"
            f"📦 État : {item.get('status', '?')}\n"
            f"💾 Taille : {item.get('size_title') or '?'}"
        ),
        "color": 0xE67E22 if casse else 0x09B1BA,
    }
    if photo:
        embed["image"] = {"url": photo}
    requests.post(WEBHOOK_URL, json={"embeds": [embed]}, timeout=15)
    time.sleep(1)  # evite le rate limit Discord


def main():
    existait = os.path.exists(FICHIER_VUS)
    vus = charger_vus()
    premiere_passe = not existait  # tout premier lancement : on memorise sans spammer
    session = nouvelle_session()

    reussies = 0
    for mot in RECHERCHES:
        try:
            items = chercher(session, mot)
            reussies += 1
        except PermissionError:
            session = nouvelle_session()
            continue
        except Exception as e:
            print("Erreur :", e)
            continue

        for item in items:
            iid = str(item["id"])
            if iid in vus:
                continue
            vus.add(iid)
            if not premiere_passe and est_interessante(item):
                envoyer_discord(item)
                print("Envoyee :", item.get("title"))
        time.sleep(3)

    if reussies == 0:
        print("ECHEC : Vinted n'a repondu a aucune recherche (blocage probable).")
        sys.exit(1)

    sauver_vus(vus)


if __name__ == "__main__":
    main()
