#!/usr/bin/env python3
"""Zeigt Fotos eines Ordners als Diashow im TV-Browser an."""

import argparse
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import shutil
import stat
import threading
import time
import unicodedata
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from functools import lru_cache
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from xml.etree import ElementTree


COLLAGE_LAYOUTS = {"collage-center", "collage-mosaic", "collage-column", "collage-offset", "collage-panorama"}
PASTEL_LEVELS = {"intense", "rich", "muted", "standard", "light"}
FRAME_TV_ENTITY = "media_player.samsung_frame"
SETTING_VALUES = {
    "passepartout": {"on", "off", "fullscreen-fit", "fullscreen-cover"} | COLLAGE_LAYOUTS,
    "kantenbreite": {"none", "thin", "medium", "wide"},
    "kantenlicht": {"off", "soft", "strong"},
    "innenabstand": {"none", "thin", "wide", "extra-wide", "extra-wide-2x", "extra-wide-4x"},
    "bildgroesse": {"large", "classic"},
    "struktur": {"paper", "smooth", "linen", "card", "none"},
    "bildintervall": {
        "0", "5", "10", "15", "20", "30", "45", "60", "120", "180", "300", "600",
        "1200", "1800", "3600", "7200", "10800", "18000", "36000", "43200", "86400",
    },
    "wiedergabe": {"play", "pause"},
    "hintergrund-quelle": {"bild", "palette"},
    "pastell-helligkeit": PASTEL_LEVELS,
    "innenabstand-pastell-helligkeit": PASTEL_LEVELS,
    "bildfarbton": {"normal", "pastel"},
    "innenabstand-bildfarbton": {"normal", "pastel"},
    "zufall-standard": {"on", "off"},
    "zufall-bild": {"on", "off"},
    "innenabstand-zufall-weiss": {"on", "off"},
    "innenabstand-zufall-bild": {"on", "off"},
}
COLOR = re.compile(r"#[a-fA-F0-9]{6}")
CLIENT_ID = re.compile(r"[a-z0-9-]{1,80}")
REVISION = re.compile(r"[a-f0-9]{64}")
PALETTE_SIZE = 5
MUSEUM_FOLDER = "Cleveland Museum (Test)"
MET_FOLDER = "The Met Museum"
FAVORITES_FOLDER = "@favorites"
MUSEUM_SEARCH_FOLDER = "@museum-search"
CHRISTMAS_TERMS = ("Nativity", "Adoration of the Shepherds", "Adoration of the Magi")
CHRISTMAS_TITLE = re.compile(r"\b(?:nativity|christmas|birth of christ|adoration of (?:the )?(?:magi|shepherds))\b", re.I)
WINTER_TERMS = ("Winter landscape", "Snow landscape", "Winter scene")
WINTER_TITLE = re.compile(
    r"^(?!.*\b(?:flowers?|still life|portrait)\b).*\b"
    r"(?:winters?|snow(?:fall|storm|drift|covered)?|blizzard|frost|ice|icy)\b",
    re.I,
)
MUSEUM_MOTIFS = (
    (("Meer", "Ozean", "Meereslandschaft"), ("sea", "seascape", "ocean")),
    (("Küste", "Küstenlandschaft", "Strand"), ("coast", "beach", "seascape")),
    (("Hafen", "Häfen"), ("harbor", "harbour", "port")),
    (("Schiff", "Schiffe", "Segelschiff", "Segelschiffe"), ("ships", "sailing ship", "sailboat")),
    (("See", "Seen"), ("lake", "lakeside")),
    (("Fluss", "Flüsse"), ("river", "river landscape")),
    (("Wasserfall", "Wasserfälle"), ("waterfall", "cascade")),
    (("Blume", "Blumen", "Blüten"), ("flowers", "blossoms", "floral still life")),
    (("Blumenstrauß", "Blumensträuße"), ("bouquet", "flower bouquet", "flower arrangement")),
    (("Sonnenblume", "Sonnenblumen"), ("sunflowers", "sunflower")),
    (("Garten", "Gärten"), ("garden", "flower garden", "park")),
    (("Wald", "Wälder"), ("forest", "woodland", "woods")),
    (("Baum", "Bäume"), ("trees", "tree")),
    (("Berg", "Berge", "Gebirge"), ("mountains", "mountain landscape", "alpine landscape")),
    (("Alpen",), ("Alps", "alpine landscape")),
    (("Landschaft", "Landschaften"), ("landscape", "countryside")),
    (("Frühling",), ("spring", "spring landscape")),
    (("Sommer",), ("summer", "summer landscape")),
    (("Herbst",), ("autumn", "fall landscape", "autumn leaves")),
    (("Winter",), ("winter", "winter landscape", "snow scene")),
    (("Schnee",), ("snow", "snow landscape", "snowfall")),
    (("Sonnenuntergang",), ("sunset", "evening sky", "dusk")),
    (("Sonnenaufgang",), ("sunrise", "dawn")),
    (("Mond", "Mondlicht"), ("moon", "moonlight", "moonlit landscape")),
    (("Tiere", "Tier"), ("animals", "wildlife")),
    (("Vogel", "Vögel"), ("birds", "bird")),
    (("Pferd", "Pferde"), ("horses", "horse")),
    (("Katze", "Katzen"), ("cats", "cat")),
    (("Hund", "Hunde"), ("dogs", "dog")),
    (("Stillleben",), ("still life", "nature morte")),
    (("Porträt", "Portrait", "Porträts"), ("portrait", "portraits")),
    (("Selbstporträt", "Selbstbildnis"), ("self-portrait", "self portrait")),
    (("Stadt", "Städte", "Stadtansicht"), ("cityscape", "city view", "urban landscape")),
    (("Kirche", "Kirchen"), ("church", "cathedral", "chapel")),
    (("Schloss", "Schlösser"), ("palace", "castle")),
    (("Burg", "Burgen"), ("castle", "fortress")),
    (("Wien",), ("Vienna", "Vienna cityscape")),
    (("Österreich",), ("Austria", "Austrian")),
    (("Venedig",), ("Venice", "Venetian")),
    (("Rom",), ("Rome", "Roman cityscape")),
    (("Florenz",), ("Florence", "Florentine")),
    (("München",), ("Munich", "Munich cityscape")),
    (("Köln",), ("Cologne", "Cologne cityscape")),
    (("Prag",), ("Prague", "Prague cityscape")),
    (("Rotes Meer",), ("Red Sea",)),
    (("Nordsee",), ("North Sea",)),
    (("Ostsee",), ("Baltic Sea",)),
)
MUSEUM_MOTIFS_BY_NAME = {
    name.casefold(): terms for names, terms in MUSEUM_MOTIFS for name in names
}
MUSEUM_MOTIFS_BY_ENGLISH_NAME = {
    terms[0].casefold(): terms for _, terms in MUSEUM_MOTIFS
}
# Permanent IDs are also used in favorites. Never renumber them.
@dataclass(frozen=True)
class Masterpiece:
    title: str
    artist: str
    date: str
    museum: str
    technique: str
    url: str


# Wikimedia Commons imageinfo, public domain / CC0. Keep URLs server-side.
MASTERPIECES = {
    1: Masterpiece('Mona Lisa', 'Leonardo da Vinci', 'um 1503–1519', 'Louvre, Paris', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/ec/Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg/1920px-Mona_Lisa%2C_by_Leonardo_da_Vinci%2C_from_C2RMF_retouched.jpg'),
    2: Masterpiece('Das letzte Abendmahl', 'Leonardo da Vinci', '1495–1498', 'Santa Maria delle Grazie, Mailand', 'Wandmalerei', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/48/The_Last_Supper_-_Leonardo_Da_Vinci_-_High_Resolution_32x16.jpg/1920px-The_Last_Supper_-_Leonardo_Da_Vinci_-_High_Resolution_32x16.jpg'),
    3: Masterpiece('Dame mit dem Hermelin', 'Leonardo da Vinci', 'um 1490', 'Czartoryski-Museum, Krakau', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/bf/Lady_with_an_Ermine_-_Leonardo_da_Vinci_%28adjusted_levels%29.jpg/1920px-Lady_with_an_Ermine_-_Leonardo_da_Vinci_%28adjusted_levels%29.jpg'),
    4: Masterpiece('Felsgrottenmadonna', 'Leonardo da Vinci', 'um 1483–1486', 'Louvre, Paris', 'Ölmalerei', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/e4/Leonardo_Da_Vinci_-_Vergine_delle_Rocce_%28Louvre%29.jpg/1920px-Leonardo_Da_Vinci_-_Vergine_delle_Rocce_%28Louvre%29.jpg'),
    5: Masterpiece('Die Geburt der Venus', 'Sandro Botticelli', 'um 1485', 'Uffizien, Florenz', 'Tempera auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/0b/Sandro_Botticelli_-_La_nascita_di_Venere_-_Google_Art_Project_-_edited.jpg/1920px-Sandro_Botticelli_-_La_nascita_di_Venere_-_Google_Art_Project_-_edited.jpg'),
    6: Masterpiece('Primavera', 'Sandro Botticelli', 'um 1482', 'Uffizien, Florenz', 'Tempera auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3c/Botticelli-primavera.jpg/1920px-Botticelli-primavera.jpg'),
    7: Masterpiece('Die Erschaffung Adams', 'Michelangelo', 'um 1511', 'Sixtinische Kapelle, Vatikan', 'Fresko', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/5b/Michelangelo_-_Creation_of_Adam_%28cropped%29.jpg/1920px-Michelangelo_-_Creation_of_Adam_%28cropped%29.jpg'),
    8: Masterpiece('Das Jüngste Gericht', 'Michelangelo', '1536–1541', 'Sixtinische Kapelle, Vatikan', 'Fresko', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/18/Last_Judgement_%28Michelangelo%29.jpg/1920px-Last_Judgement_%28Michelangelo%29.jpg'),
    9: Masterpiece('Die Schule von Athen', 'Raffael', '1509–1511', 'Vatikanische Museen', 'Fresko', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/49/%22The_School_of_Athens%22_by_Raffaello_Sanzio_da_Urbino.jpg/1920px-%22The_School_of_Athens%22_by_Raffaello_Sanzio_da_Urbino.jpg'),
    10: Masterpiece('Sixtinische Madonna', 'Raffael', '1512–1513', 'Gemäldegalerie Alte Meister, Dresden', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/7/7a/RAFAEL_-_Madonna_Sixtina_%28Gem%C3%A4ldegalerie_Alter_Meister%2C_Dresden%2C_1513-14._%C3%93leo_sobre_lienzo%2C_265_x_196_cm%29.jpg/1920px-RAFAEL_-_Madonna_Sixtina_%28Gem%C3%A4ldegalerie_Alter_Meister%2C_Dresden%2C_1513-14._%C3%93leo_sobre_lienzo%2C_265_x_196_cm%29.jpg'),
    11: Masterpiece('Die Arnolfini-Hochzeit', 'Jan van Eyck', '1434', 'National Gallery, London', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/53/The_Arnolfini_portrait_%281434%29.jpg/1920px-The_Arnolfini_portrait_%281434%29.jpg'),
    12: Masterpiece('Der Garten der Lüste', 'Hieronymus Bosch', 'um 1500', 'Prado, Madrid', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/96/The_Garden_of_earthly_delights.jpg/1920px-The_Garden_of_earthly_delights.jpg'),
    13: Masterpiece('Die Jäger im Schnee', 'Pieter Bruegel d. Ä.', '1565', 'Kunsthistorisches Museum, Wien', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/d/d8/Pieter_Bruegel_the_Elder_-_Hunters_in_the_Snow_%28Winter%29_-_Google_Art_Project.jpg/1920px-Pieter_Bruegel_the_Elder_-_Hunters_in_the_Snow_%28Winter%29_-_Google_Art_Project.jpg'),
    14: Masterpiece('Der Turmbau zu Babel', 'Pieter Bruegel d. Ä.', '1563', 'Kunsthistorisches Museum, Wien', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/f/fc/Pieter_Bruegel_the_Elder_-_The_Tower_of_Babel_%28Vienna%29_-_Google_Art_Project_-_edited.jpg/1920px-Pieter_Bruegel_the_Elder_-_The_Tower_of_Babel_%28Vienna%29_-_Google_Art_Project_-_edited.jpg'),
    15: Masterpiece('Die Bauernhochzeit', 'Pieter Bruegel d. Ä.', 'um 1568', 'Kunsthistorisches Museum, Wien', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/7/70/Pieter_Bruegel_the_Elder_-_Peasant_Wedding_-_Google_Art_Project_2.jpg/1920px-Pieter_Bruegel_the_Elder_-_Peasant_Wedding_-_Google_Art_Project_2.jpg'),
    16: Masterpiece('Die Gesandten', 'Hans Holbein d. J.', '1533', 'National Gallery, London', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/88/Hans_Holbein_the_Younger_-_The_Ambassadors_-_Google_Art_Project.jpg/1920px-Hans_Holbein_the_Younger_-_The_Ambassadors_-_Google_Art_Project.jpg'),
    17: Masterpiece('Selbstbildnis im Pelzrock', 'Albrecht Dürer', '1500', 'Alte Pinakothek, München', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/d/dc/Albrecht_D%C3%BCrer_-_1500_self-portrait_%28High_resolution_and_detail%29.jpg/1920px-Albrecht_D%C3%BCrer_-_1500_self-portrait_%28High_resolution_and_detail%29.jpg'),
    18: Masterpiece('Venus von Urbino', 'Tizian', '1538', 'Uffizien, Florenz', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/bb/Tiziano_-_Venere_di_Urbino_-_Google_Art_Project.jpg/1920px-Tiziano_-_Venere_di_Urbino_-_Google_Art_Project.jpg'),
    20: Masterpiece('Das Begräbnis des Grafen von Orgaz', 'El Greco', '1586–1588', 'Santo Tomé, Toledo', 'Öl auf Leinwand', 'https://upload.wikimedia.org/wikipedia/commons/f/ff/El_Greco_-_The_Burial_of_the_Count_of_Orgaz.JPG'),
    21: Masterpiece('Die Berufung des heiligen Matthäus', 'Caravaggio', '1599–1600', 'San Luigi dei Francesi, Rom', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/59/Caravaggio_%E2%80%94_The_Calling_of_Saint_Matthew.jpg/1920px-Caravaggio_%E2%80%94_The_Calling_of_Saint_Matthew.jpg'),
    22: Masterpiece('Medusa', 'Caravaggio', 'um 1597', 'Uffizien, Florenz', 'Öl auf Leinwand auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/15/Caravaggio_-_Medusa_-_Google_Art_Project.jpg/1920px-Caravaggio_-_Medusa_-_Google_Art_Project.jpg'),
    23: Masterpiece('Judith enthauptet Holofernes', 'Artemisia Gentileschi', 'um 1620', 'Uffizien, Florenz', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/b7/Judit_decapitando_a_Holofernes%2C_por_Artemisia_Gentileschi.jpg/1920px-Judit_decapitando_a_Holofernes%2C_por_Artemisia_Gentileschi.jpg'),
    24: Masterpiece('Las Meninas', 'Diego Velázquez', '1656', 'Prado, Madrid', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/31/Las_Meninas%2C_by_Diego_Vel%C3%A1zquez%2C_from_Prado_in_Google_Earth.jpg/1920px-Las_Meninas%2C_by_Diego_Vel%C3%A1zquez%2C_from_Prado_in_Google_Earth.jpg'),
    25: Masterpiece('Die Nachtwache', 'Rembrandt van Rijn', '1642', 'Rijksmuseum, Amsterdam', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3a/La_ronda_de_noche%2C_por_Rembrandt_van_Rijn.jpg/1920px-La_ronda_de_noche%2C_por_Rembrandt_van_Rijn.jpg'),
    26: Masterpiece('Die Anatomie des Dr. Tulp', 'Rembrandt van Rijn', '1632', 'Mauritshuis, Den Haag', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/4d/Rembrandt_-_The_Anatomy_Lesson_of_Dr_Nicolaes_Tulp.jpg/1920px-Rembrandt_-_The_Anatomy_Lesson_of_Dr_Nicolaes_Tulp.jpg'),
    27: Masterpiece('Die Rückkehr des verlorenen Sohnes', 'Rembrandt van Rijn', 'um 1668', 'Eremitage, Sankt Petersburg', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/93/Rembrandt_Harmensz_van_Rijn_-_Return_of_the_Prodigal_Son_-_Google_Art_Project.jpg/1920px-Rembrandt_Harmensz_van_Rijn_-_Return_of_the_Prodigal_Son_-_Google_Art_Project.jpg'),
    28: Masterpiece('Das Mädchen mit dem Perlenohrring', 'Johannes Vermeer', 'um 1665', 'Mauritshuis, Den Haag', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/0f/1665_Girl_with_a_Pearl_Earring.jpg/1920px-1665_Girl_with_a_Pearl_Earring.jpg'),
    29: Masterpiece('Dienstmagd mit Milchkrug', 'Johannes Vermeer', 'um 1660', 'Rijksmuseum, Amsterdam', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/2/20/Johannes_Vermeer_-_Het_melkmeisje_-_Google_Art_Project.jpg/1920px-Johannes_Vermeer_-_Het_melkmeisje_-_Google_Art_Project.jpg'),
    30: Masterpiece('Ansicht von Delft', 'Johannes Vermeer', 'um 1660–1661', 'Mauritshuis, Den Haag', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a2/Vermeer-view-of-delft.jpg/1920px-Vermeer-view-of-delft.jpg'),
    31: Masterpiece('Die Malkunst', 'Johannes Vermeer', 'um 1666–1668', 'Kunsthistorisches Museum, Wien', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/5e/Jan_Vermeer_-_The_Art_of_Painting_-_Google_Art_Project.jpg/1920px-Jan_Vermeer_-_The_Art_of_Painting_-_Google_Art_Project.jpg'),
    32: Masterpiece('Die Schaukel', 'Jean-Honoré Fragonard', 'um 1767', 'Wallace Collection, London', 'Öl auf Leinwand', 'https://upload.wikimedia.org/wikipedia/commons/8/83/The_Swing_%28P430%29.jpg'),
    33: Masterpiece('Der Tod des Marat', 'Jacques-Louis David', '1793', 'Königliche Museen der Schönen Künste, Brüssel', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/aa/Death_of_Marat_by_David.jpg/1920px-Death_of_Marat_by_David.jpg'),
    35: Masterpiece('Der Schwur der Horatier', 'Jacques-Louis David', '1784', 'Louvre, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/bd/Le_Serment_des_Horaces_-_Jacques-Louis_David_-_Mus%C3%A9e_du_Louvre_Peintures_INV_3692_%3B_MR_1432.jpg/1920px-Le_Serment_des_Horaces_-_Jacques-Louis_David_-_Mus%C3%A9e_du_Louvre_Peintures_INV_3692_%3B_MR_1432.jpg'),
    36: Masterpiece('Die Erschießung der Aufständischen am 3. Mai 1808', 'Francisco de Goya', '1814', 'Prado, Madrid', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/f/fd/El_Tres_de_Mayo%2C_by_Francisco_de_Goya%2C_from_Prado_thin_black_margin.jpg/1920px-El_Tres_de_Mayo%2C_by_Francisco_de_Goya%2C_from_Prado_thin_black_margin.jpg'),
    37: Masterpiece('Saturn verschlingt seinen Sohn', 'Francisco de Goya', 'um 1820–1823', 'Prado, Madrid', 'Wandmalerei auf Leinwand übertragen', 'https://upload.wikimedia.org/wikipedia/commons/8/82/Francisco_de_Goya%2C_Saturno_devorando_a_su_hijo_%281819-1823%29.jpg'),
    38: Masterpiece('Die Freiheit führt das Volk', 'Eugène Delacroix', '1830', 'Louvre, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/02/La_Libert%C3%A9_guidant_le_peuple_-_Eug%C3%A8ne_Delacroix_-_Mus%C3%A9e_du_Louvre_Peintures_RF_129_-_apr%C3%A8s_restauration_2024.jpg/1920px-La_Libert%C3%A9_guidant_le_peuple_-_Eug%C3%A8ne_Delacroix_-_Mus%C3%A9e_du_Louvre_Peintures_RF_129_-_apr%C3%A8s_restauration_2024.jpg'),
    39: Masterpiece('Das Floß der Medusa', 'Théodore Géricault', '1818–1819', 'Louvre, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/15/JEAN_LOUIS_TH%C3%89ODORE_G%C3%89RICAULT_-_La_Balsa_de_la_Medusa_%28Museo_del_Louvre%2C_1818-19%29.jpg/1920px-JEAN_LOUIS_TH%C3%89ODORE_G%C3%89RICAULT_-_La_Balsa_de_la_Medusa_%28Museo_del_Louvre%2C_1818-19%29.jpg'),
    40: Masterpiece('Die große Odaliske', 'Jean-Auguste-Dominique Ingres', '1814', 'Louvre, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/d/df/La_grande_odalisque_-_Jean-Auguste_Dominique_Ingres_-_Mus%C3%A9e_du_Louvre_Peintures_RF_1158.jpg/1920px-La_grande_odalisque_-_Jean-Auguste_Dominique_Ingres_-_Mus%C3%A9e_du_Louvre_Peintures_RF_1158.jpg'),
    41: Masterpiece('Der Wanderer über dem Nebelmeer', 'Caspar David Friedrich', 'um 1818', 'Hamburger Kunsthalle', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/af/Caspar_David_Friedrich_-_Wanderer_above_the_Sea_of_Fog.jpeg/1920px-Caspar_David_Friedrich_-_Wanderer_above_the_Sea_of_Fog.jpeg'),
    42: Masterpiece('Der Mönch am Meer', 'Caspar David Friedrich', '1808–1810', 'Alte Nationalgalerie, Berlin', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/2/21/Caspar_David_Friedrich_-_Der_M%C3%B6nch_am_Meer_-_Google_Art_Project.jpg/1920px-Caspar_David_Friedrich_-_Der_M%C3%B6nch_am_Meer_-_Google_Art_Project.jpg'),
    43: Masterpiece('Das Eismeer', 'Caspar David Friedrich', '1823–1824', 'Hamburger Kunsthalle', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/0c/Caspar_David_Friedrich_-_Das_Eismeer_-_Hamburger_Kunsthalle_-_02.jpg/1920px-Caspar_David_Friedrich_-_Das_Eismeer_-_Hamburger_Kunsthalle_-_02.jpg'),
    44: Masterpiece('Die letzte Fahrt der Temeraire', 'J. M. W. Turner', '1839', 'National Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/30/The_Fighting_Temeraire%2C_JMW_Turner%2C_National_Gallery.jpg/1920px-The_Fighting_Temeraire%2C_JMW_Turner%2C_National_Gallery.jpg'),
    45: Masterpiece('Regen, Dampf und Geschwindigkeit', 'J. M. W. Turner', '1844', 'National Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/35/Rain_Steam_and_Speed_the_Great_Western_Railway.jpg/1920px-Rain_Steam_and_Speed_the_Great_Western_Railway.jpg'),
    46: Masterpiece('Der Heuwagen', 'John Constable', '1821', 'National Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/0f/John_Constable_-_The_Hay_Wain_%281821%29_-_National_Gallery.jpg/1920px-John_Constable_-_The_Hay_Wain_%281821%29_-_National_Gallery.jpg'),
    47: Masterpiece('Ophelia', 'John Everett Millais', '1851–1852', 'Tate, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/94/John_Everett_Millais_-_Ophelia_-_Google_Art_Project.jpg/1920px-John_Everett_Millais_-_Ophelia_-_Google_Art_Project.jpg'),
    48: Masterpiece('Die Lady von Shalott', 'John William Waterhouse', '1888', 'Tate, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/f/fd/John_William_Waterhouse_-_The_Lady_of_Shalott_-_Google_Art_Project_edit.jpg/1920px-John_William_Waterhouse_-_The_Lady_of_Shalott_-_Google_Art_Project_edit.jpg'),
    49: Masterpiece('Die Ährenleserinnen', 'Jean-François Millet', '1857', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/1f/Jean-Fran%C3%A7ois_Millet_-_Gleaners_-_Google_Art_Project_2.jpg/1920px-Jean-Fran%C3%A7ois_Millet_-_Gleaners_-_Google_Art_Project_2.jpg'),
    50: Masterpiece('Das Angelusläuten', 'Jean-François Millet', '1857–1859', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/17/JEAN-FRAN%C3%87OIS_MILLET_-_El_%C3%81ngelus_%28Museo_de_Orsay%2C_1857-1859._%C3%93leo_sobre_lienzo%2C_55.5_x_66_cm%29.jpg/1920px-JEAN-FRAN%C3%87OIS_MILLET_-_El_%C3%81ngelus_%28Museo_de_Orsay%2C_1857-1859._%C3%93leo_sobre_lienzo%2C_55.5_x_66_cm%29.jpg'),
    51: Masterpiece('Ein Begräbnis in Ornans', 'Gustave Courbet', '1849–1850', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a0/Gustave_Courbet_-_A_Burial_at_Ornans_-_Google_Art_Project_2.jpg/1920px-Gustave_Courbet_-_A_Burial_at_Ornans_-_Google_Art_Project_2.jpg'),
    53: Masterpiece('Whistlers Mutter', 'James McNeill Whistler', '1871', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/1b/Whistlers_Mother_high_res.jpg/1920px-Whistlers_Mother_high_res.jpg'),
    54: Masterpiece('Die Klinik des Dr. Gross', 'Thomas Eakins', '1875', 'Philadelphia Museum of Art und PAFA', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/41/Thomas_Eakins%2C_American_-_Portrait_of_Dr._Samuel_D._Gross_%28The_Gross_Clinic%29_-_Google_Art_Project.jpg/1920px-Thomas_Eakins%2C_American_-_Portrait_of_Dr._Samuel_D._Gross_%28The_Gross_Clinic%29_-_Google_Art_Project.jpg'),
    55: Masterpiece('Sternennacht', 'Vincent van Gogh', '1889', 'Museum of Modern Art, New York', 'Öl auf Leinwand', 'https://upload.wikimedia.org/wikipedia/commons/6/66/VanGogh-starry_night_ballance1.jpg'),
    56: Masterpiece('Sternennacht über der Rhône', 'Vincent van Gogh', '1888', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/01/Vincent_van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg/1920px-Vincent_van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg'),
    57: Masterpiece('Caféterrasse am Abend', 'Vincent van Gogh', '1888', 'Kröller-Müller Museum, Otterlo', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/86/Van_Gogh_-_Terrace_of_a_Caf%C3%A9_at_Night_%28Place_du_Forum%29_1888.jpg/1920px-Van_Gogh_-_Terrace_of_a_Caf%C3%A9_at_Night_%28Place_du_Forum%29_1888.jpg'),
    58: Masterpiece('Die Kartoffelesser', 'Vincent van Gogh', '1885', 'Van Gogh Museum, Amsterdam', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c6/De_aardappeleters_-_s0005V1962_-_Van_Gogh_Museum.jpg/1920px-De_aardappeleters_-_s0005V1962_-_Van_Gogh_Museum.jpg'),
    59: Masterpiece('Schwertlilien', 'Vincent van Gogh', '1889', 'Getty Museum, Los Angeles', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3e/Irises-Vincent_van_Gogh.jpg/1920px-Irises-Vincent_van_Gogh.jpg'),
    60: Masterpiece('Das Nachtcafé', 'Vincent van Gogh', '1888', 'Yale University Art Gallery', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/45/Van_Gogh_-_The_Night_Caf%C3%A9_%281888%29.jpg/1920px-Van_Gogh_-_The_Night_Caf%C3%A9_%281888%29.jpg'),
    61: Masterpiece('Das Schlafzimmer in Arles', 'Vincent van Gogh', '1888', 'Van Gogh Museum, Amsterdam', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/7/76/Vincent_van_Gogh_-_De_slaapkamer_-_Google_Art_Project.jpg/1920px-Vincent_van_Gogh_-_De_slaapkamer_-_Google_Art_Project.jpg'),
    62: Masterpiece('Zwölf Sonnenblumen in einer Vase', 'Vincent van Gogh', '1888', 'Neue Pinakothek, München', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/b4/Vincent_Willem_van_Gogh_128.jpg/1920px-Vincent_Willem_van_Gogh_128.jpg'),
    63: Masterpiece('Weizenfeld mit Krähen', 'Vincent van Gogh', '1890', 'Van Gogh Museum, Amsterdam', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a1/Korenveld_met_kraaien_-_s0149V1962_-_Van_Gogh_Museum.jpg/1920px-Korenveld_met_kraaien_-_s0149V1962_-_Van_Gogh_Museum.jpg'),
    64: Masterpiece('Mandelblüte', 'Vincent van Gogh', '1890', 'Van Gogh Museum, Amsterdam', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/6/68/Vincent_van_Gogh_-_Almond_blossom_-_Google_Art_Project.jpg/1920px-Vincent_van_Gogh_-_Almond_blossom_-_Google_Art_Project.jpg'),
    65: Masterpiece('Die Kirche von Auvers', 'Vincent van Gogh', '1890', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ad/Vincent_van_Gogh_-_The_Church_in_Auvers-sur-Oise%2C_View_from_the_Chevet_-_Google_Art_Project.jpg/1920px-Vincent_van_Gogh_-_The_Church_in_Auvers-sur-Oise%2C_View_from_the_Chevet_-_Google_Art_Project.jpg'),
    66: Masterpiece('Weizenfeld mit Zypressen', 'Vincent van Gogh', '1889', 'The Metropolitan Museum of Art, New York', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/ce/Wheat-Field-with-Cypresses-%281889%29-Vincent-van-Gogh-Met.jpg/1920px-Wheat-Field-with-Cypresses-%281889%29-Vincent-van-Gogh-Met.jpg'),
    67: Masterpiece('Die großen Platanen', 'Vincent van Gogh', '1889', 'Cleveland Museum of Art', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/d/d4/The_Large_Plane_Trees_%28Road_Menders_at_Saint-R%C3%A9my%29%2C_by_Vincent_van_Gogh%2C_Cleveland_Museum_of_Art%2C_1947.209.jpg/1920px-The_Large_Plane_Trees_%28Road_Menders_at_Saint-R%C3%A9my%29%2C_by_Vincent_van_Gogh%2C_Cleveland_Museum_of_Art%2C_1947.209.jpg'),
    68: Masterpiece('Impression, Sonnenaufgang', 'Claude Monet', '1872', 'Musée Marmottan Monet, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/59/Monet_-_Impression%2C_Sunrise.jpg/1920px-Monet_-_Impression%2C_Sunrise.jpg'),
    69: Masterpiece('Frau mit Sonnenschirm', 'Claude Monet', '1875', 'National Gallery of Art, Washington', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/1b/Claude_Monet_-_Woman_with_a_Parasol_-_Madame_Monet_and_Her_Son_-_Google_Art_Project.jpg/1920px-Claude_Monet_-_Woman_with_a_Parasol_-_Madame_Monet_and_Her_Son_-_Google_Art_Project.jpg'),
    70: Masterpiece('Wolkenspiegelungen im Seerosenteich', 'Claude Monet', '1914–1926', 'Museum of Modern Art, New York', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/4b/Reflections_of_Clouds_on_the_Water-Lily_Pond.jpg/1920px-Reflections_of_Clouds_on_the_Water-Lily_Pond.jpg'),
    71: Masterpiece('Mohnfeld bei Argenteuil', 'Claude Monet', '1873', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/89/Claude_Monet_-_Poppy_Field_-_Google_Art_Project.jpg/1920px-Claude_Monet_-_Poppy_Field_-_Google_Art_Project.jpg'),
    72: Masterpiece('Die Elster', 'Claude Monet', '1868–1869', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/7/78/Claude_Monet_-_The_Magpie_-_Google_Art_Project.jpg/1920px-Claude_Monet_-_The_Magpie_-_Google_Art_Project.jpg'),
    73: Masterpiece('Der Bahnhof Saint-Lazare', 'Claude Monet', '1877', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/96/La_Gare_Saint-Lazare_-_Claude_Monet.jpg/1920px-La_Gare_Saint-Lazare_-_Claude_Monet.jpg'),
    74: Masterpiece('Das Frühstück der Ruderer', 'Pierre-Auguste Renoir', '1880–1881', 'Phillips Collection, Washington', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/8d/Pierre-Auguste_Renoir_-_Luncheon_of_the_Boating_Party_-_Google_Art_Project.jpg/1920px-Pierre-Auguste_Renoir_-_Luncheon_of_the_Boating_Party_-_Google_Art_Project.jpg'),
    75: Masterpiece('Tanz im Moulin de la Galette', 'Pierre-Auguste Renoir', '1876', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/6/6f/Renoir%2C_Pierre-Auguste_-_Dance_at_Le_Moulin_de_la_Galette%2C_1876.jpg/1920px-Renoir%2C_Pierre-Auguste_-_Dance_at_Le_Moulin_de_la_Galette%2C_1876.jpg'),
    76: Masterpiece('Zwei Schwestern auf der Terrasse', 'Pierre-Auguste Renoir', '1881', 'Art Institute of Chicago', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/f/f6/Two_Sisters_%28On_the_Terrace%29.jpg/1920px-Two_Sisters_%28On_the_Terrace%29.jpg'),
    77: Masterpiece('Eine Bar in den Folies Bergère', 'Édouard Manet', '1882', 'Courtauld Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/b1/%22Un_Bar_aux_Folies-Berg%C3%A8re%22_by_%C3%89douard_Manet_%281882%29.jpg/1920px-%22Un_Bar_aux_Folies-Berg%C3%A8re%22_by_%C3%89douard_Manet_%281882%29.jpg'),
    78: Masterpiece('Olympia', 'Édouard Manet', '1863', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c5/Edouard_Manet_-_Olympia_-_Google_Art_ProjectFXD.jpg/1920px-Edouard_Manet_-_Olympia_-_Google_Art_ProjectFXD.jpg'),
    79: Masterpiece('Das Frühstück im Grünen', 'Édouard Manet', '1863', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/90/Edouard_Manet_-_Luncheon_on_the_Grass_-_Google_Art_Project.jpg/1920px-Edouard_Manet_-_Luncheon_on_the_Grass_-_Google_Art_Project.jpg'),
    80: Masterpiece('Die Eisenbahn', 'Édouard Manet', '1873', 'National Gallery of Art, Washington', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/7/74/Edouard_Manet_-_Le_Chemin_de_fer_-_Google_Art_Project.jpg/1920px-Edouard_Manet_-_Le_Chemin_de_fer_-_Google_Art_Project.jpg'),
    81: Masterpiece('Die Tanzklasse', 'Edgar Degas', 'um 1875', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/3a/Edgar_Degas_-_La_Classe_de_danse.jpg/1920px-Edgar_Degas_-_La_Classe_de_danse.jpg'),
    82: Masterpiece('Der Absinth', 'Edgar Degas', '1875–1876', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/e8/Edgar_Degas_-_In_a_Caf%C3%A9_-_Google_Art_Project_2.jpg/1920px-Edgar_Degas_-_In_a_Caf%C3%A9_-_Google_Art_Project_2.jpg'),
    83: Masterpiece('Straße in Paris bei Regen', 'Gustave Caillebotte', '1877', 'Art Institute of Chicago', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/17/Gustave_Caillebotte_-_Paris_Street%3B_Rainy_Day_-_Google_Art_Project.jpg/1920px-Gustave_Caillebotte_-_Paris_Street%3B_Rainy_Day_-_Google_Art_Project.jpg'),
    84: Masterpiece('Ein Sonntagnachmittag auf der Insel La Grande Jatte', 'Georges Seurat', '1884–1886', 'Art Institute of Chicago', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/7/7d/A_Sunday_on_La_Grande_Jatte%2C_Georges_Seurat%2C_1884.jpg/1920px-A_Sunday_on_La_Grande_Jatte%2C_Georges_Seurat%2C_1884.jpg'),
    85: Masterpiece('Badende bei Asnières', 'Georges Seurat', '1884', 'National Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/eb/Baigneurs_a_Asnieres.jpg/1920px-Baigneurs_a_Asnieres.jpg'),
    86: Masterpiece('Die Kartenspieler', 'Paul Cézanne', 'um 1890–1895', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/6/69/Les_Joueurs_de_cartes%2C_par_Paul_C%C3%A9zanne.jpg/1920px-Les_Joueurs_de_cartes%2C_par_Paul_C%C3%A9zanne.jpg'),
    87: Masterpiece('Die großen Badenden', 'Paul Cézanne', 'um 1898–1905', 'Philadelphia Museum of Art', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/2/25/Paul_C%C3%A9zanne%2C_French_-_The_Large_Bathers_-_Google_Art_Project.jpg/1920px-Paul_C%C3%A9zanne%2C_French_-_The_Large_Bathers_-_Google_Art_Project.jpg'),
    88: Masterpiece('Woher kommen wir? Wer sind wir? Wohin gehen wir?', 'Paul Gauguin', '1897–1898', 'Museum of Fine Arts, Boston', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/0a/Gauguin_-_Where_Do_We_Come_From%3F_What_Are_We%3F_Where_Are_We_Going%3F_%281897-98%29.jpg/1920px-Gauguin_-_Where_Do_We_Come_From%3F_What_Are_We%3F_Where_Are_We_Going%3F_%281897-98%29.jpg'),
    89: Masterpiece('Der gelbe Christus', 'Paul Gauguin', '1889', 'Buffalo AKG Art Museum', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/54/Paul_Gauguin_-_The_Yellow_Christ_%28Le_Christ_jaune%29_1889.jpg/1920px-Paul_Gauguin_-_The_Yellow_Christ_%28Le_Christ_jaune%29_1889.jpg'),
    90: Masterpiece('Die schlafende Zigeunerin', 'Henri Rousseau', '1897', 'Museum of Modern Art, New York', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/06/La_Boh%C3%A9mienne_endormie.jpg/1920px-La_Boh%C3%A9mienne_endormie.jpg'),
    91: Masterpiece('Der Traum', 'Henri Rousseau', '1910', 'Museum of Modern Art, New York', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/eb/Henri_Rousseau_-_Le_R%C3%AAve_-_Google_Art_Project.jpg/1920px-Henri_Rousseau_-_Le_R%C3%AAve_-_Google_Art_Project.jpg'),
    92: Masterpiece('Der Kuss', 'Gustav Klimt', '1908–1909', 'Belvedere, Wien', 'Öl und Blattgold auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/40/The_Kiss_-_Gustav_Klimt_-_Google_Cultural_Institute.jpg/1920px-The_Kiss_-_Gustav_Klimt_-_Google_Cultural_Institute.jpg'),
    93: Masterpiece('Adele Bloch-Bauer I', 'Gustav Klimt', '1907', 'Neue Galerie, New York', 'Öl, Silber und Gold auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/18/Gustav_Klimt%2C_1907%2C_Adele_Bloch-Bauer_I%2C_Neue_Galerie_New_York.jpg/1920px-Gustav_Klimt%2C_1907%2C_Adele_Bloch-Bauer_I%2C_Neue_Galerie_New_York.jpg'),
    95: Masterpiece('Der Schrei', 'Edvard Munch', '1893', 'Nationalmuseum, Oslo', 'Mischtechnik auf Karton', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c5/Edvard_Munch%2C_1893%2C_The_Scream%2C_oil%2C_tempera_and_pastel_on_cardboard%2C_91_x_73_cm%2C_National_Gallery_of_Norway.jpg/1920px-Edvard_Munch%2C_1893%2C_The_Scream%2C_oil%2C_tempera_and_pastel_on_cardboard%2C_91_x_73_cm%2C_National_Gallery_of_Norway.jpg'),
    97: Masterpiece('Die Toteninsel', 'Arnold Böcklin', '1880', 'Kunstmuseum Basel', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/d/de/Arnold_B%C3%B6cklin_-_Die_Toteninsel_I_%28Basel%2C_Kunstmuseum%29.jpg/1920px-Arnold_B%C3%B6cklin_-_Die_Toteninsel_I_%28Basel%2C_Kunstmuseum%29.jpg'),
    98: Masterpiece('Der Pferdemarkt', 'Rosa Bonheur', '1852–1855', 'The Metropolitan Museum of Art, New York', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c6/Rosa_Bonheur%2C_The_Horse_Fair%2C_1852%E2%80%9355.jpg/1920px-Rosa_Bonheur%2C_The_Horse_Fair%2C_1852%E2%80%9355.jpg'),
    101: Masterpiece('Flaming June', 'Frederic Leighton', '1895', 'Museo de Arte de Ponce', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/8d/Flaming_June%2C_by_Frederic_Lord_Leighton_%281830-1896%29.jpg/1920px-Flaming_June%2C_by_Frederic_Lord_Leighton_%281830-1896%29.jpg'),
    106: Masterpiece('Die Parkettschleifer', 'Gustave Caillebotte', '1875', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c0/Gustave_Caillebotte_-_The_Floor_Planers_-_Google_Art_Project.jpg/1920px-Gustave_Caillebotte_-_The_Floor_Planers_-_Google_Art_Project.jpg'),
    107: Masterpiece('Washington überquert den Delaware', 'Emanuel Leutze', '1851', 'The Metropolitan Museum of Art, New York', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/95/Washington_Crossing_the_Delaware_by_Emanuel_Leutze%2C_MMA-NYC%2C_1851.jpg/1920px-Washington_Crossing_the_Delaware_by_Emanuel_Leutze%2C_MMA-NYC%2C_1851.jpg'),
    108: Masterpiece('Die Geburt der Venus', 'Alexandre Cabanel', '1863', 'Musée d’Orsay, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/b2/Alexandre_Cabanel_-_The_Birth_of_Venus_-_Google_Art_Project_2.jpg/1920px-Alexandre_Cabanel_-_The_Birth_of_Venus_-_Google_Art_Project_2.jpg'),
    109: Masterpiece('Der Distelfink', 'Carel Fabritius', '1654', 'Mauritshuis, Den Haag', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/6/64/Fabritius-vink.jpg/1920px-Fabritius-vink.jpg'),
    111: Masterpiece('Christus im Sturm auf dem See Genezareth', 'Rembrandt van Rijn', '1633', 'Isabella Stewart Gardner Museum, Boston', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/f/f3/Rembrandt_Christ_in_the_Storm_on_the_Lake_of_Galilee.jpg/1920px-Rembrandt_Christ_in_the_Storm_on_the_Lake_of_Galilee.jpg'),
    112: Masterpiece('Der letzte Tag von Pompeji', 'Karl Brjullow', '1830–1833', 'Russisches Museum, Sankt Petersburg', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/ec/Karl_Brullov_-_The_Last_Day_of_Pompeii_-_Google_Art_Project.jpg/1920px-Karl_Brullov_-_The_Last_Day_of_Pompeii_-_Google_Art_Project.jpg'),
}
ITALIAN_ADDITIONS = {
    201: Masterpiece('Die Hochzeit zu Kana', 'Paolo Veronese', '1562–1563', 'Louvre, Paris', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/e/e0/Paolo_Veronese_008.jpg/1920px-Paolo_Veronese_008.jpg'),
    202: Masterpiece('Das Gastmahl im Hause des Levi', 'Paolo Veronese', '1573', 'Gallerie dell’Accademia, Venedig', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/48/The_Feast_in_the_House_of_Levi_by_Paolo_Veronese_%28edited_2%29.jpg/1920px-The_Feast_in_the_House_of_Levi_by_Paolo_Veronese_%28edited_2%29.jpg'),
    203: Masterpiece('Das Gewitter', 'Giorgione', 'um 1505–1508', 'Gallerie dell’Accademia, Venedig', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/8a/Giorgione_-_Das_Gewitter.jpg/1920px-Giorgione_-_Das_Gewitter.jpg'),
    204: Masterpiece('Schlummernde Venus', 'Giorgione und Tizian', 'um 1510', 'Gemäldegalerie Alte Meister, Dresden', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/8/86/Giorgione_-_Sleeping_Venus_-_Google_Art_Project_2.jpg/1920px-Giorgione_-_Sleeping_Venus_-_Google_Art_Project_2.jpg'),
    207: Masterpiece('Die Taufe Christi', 'Piero della Francesca', 'um 1450', 'National Gallery, London', 'Tempera auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/5a/Piero_della_Francesca_-_Baptism_of_Christ_-_WGA17595.jpg/1920px-Piero_della_Francesca_-_Baptism_of_Christ_-_WGA17595.jpg'),
    209: Masterpiece('Venus und Mars', 'Sandro Botticelli', 'um 1485', 'National Gallery, London', 'Tempera und Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/1/1d/Venus_and_Mars_National_Gallery.jpg/1920px-Venus_and_Mars_National_Gallery.jpg'),
    211: Masterpiece('Anna selbdritt', 'Leonardo da Vinci', 'um 1503–1519', 'Louvre, Paris', 'Öl auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/f/f8/Sainte_Anne_Leonard.jpg/1920px-Sainte_Anne_Leonard.jpg'),
    214: Masterpiece('Bacchus und Ariadne', 'Tizian', '1520–1523', 'National Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/be/Titian_Bacchus_and_Ariadne.jpg/1920px-Titian_Bacchus_and_Ariadne.jpg'),
    215: Masterpiece('Bacchus', 'Caravaggio', 'um 1598', 'Uffizien, Florenz', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/0/02/Bacchus_by_Caravaggio_1.jpg/1920px-Bacchus_by_Caravaggio_1.jpg'),
    216: Masterpiece('Das Abendmahl in Emmaus', 'Caravaggio', '1601', 'National Gallery, London', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/4/4d/1602-3_Caravaggio%2CSupper_at_Emmaus_National_Gallery%2C_London.jpg/1920px-1602-3_Caravaggio%2CSupper_at_Emmaus_National_Gallery%2C_London.jpg'),
    217: Masterpiece('Die Grablegung Christi', 'Caravaggio', '1602–1604', 'Vatikanische Museen', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/3/34/The_Entombment_of_Christ-Caravaggio_%28c.1602-3%29.jpg/1920px-The_Entombment_of_Christ-Caravaggio_%28c.1602-3%29.jpg'),
    219: Masterpiece('Die Schlacht von San Romano', 'Paolo Uccello', 'um 1438–1440', 'National Gallery, London', 'Tempera auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/9/98/San_Romano_Battle_%28Paolo_Uccello%2C_London%29_01.jpg/1920px-San_Romano_Battle_%28Paolo_Uccello%2C_London%29_01.jpg'),
    220: Masterpiece('Der Kuss', 'Francesco Hayez', '1859', 'Pinacoteca di Brera, Mailand', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c6/El_Beso_%28Pinacoteca_de_Brera%2C_Mil%C3%A1n%2C_1859%29.jpg/1920px-El_Beso_%28Pinacoteca_de_Brera%2C_Mil%C3%A1n%2C_1859%29.jpg'),
    221: Masterpiece('Der Canal Grande vom Palazzo Flangini aus', 'Canaletto', 'um 1738', 'Getty Museum, Los Angeles', 'Öl auf Leinwand', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/c/c7/Canaletto_Grand_Canal_from_Palazzo_Flangini_-_JPGM.jpg/1920px-Canaletto_Grand_Canal_from_Palazzo_Flangini_-_JPGM.jpg'),
    227: Masterpiece('Ognissanti-Madonna', 'Giotto di Bondone', 'um 1310', 'Uffizien, Florenz', 'Tempera auf Holz', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/5/57/Giotto%2C_1267_Around-1337_-_Maest%C3%A0_-_Google_Art_Project.jpg/1920px-Giotto%2C_1267_Around-1337_-_Maest%C3%A0_-_Google_Art_Project.jpg'),
    228: Masterpiece('Der Zinsgroschen', 'Masaccio', 'um 1425', 'Brancacci-Kapelle, Florenz', 'Fresko', 'https://thumb.wikimedia.org/wikipedia/commons/thumb/b/b3/The_Tribute_Money_by_Masaccio.jpg/1920px-The_Tribute_Money_by_Masaccio.jpg'),
}
COMMONS_WORKS = {**MASTERPIECES, **ITALIAN_ADDITIONS}
COMMONS_HOSTS = ("thumb.wikimedia.org", "upload.wikimedia.org")
MASTERPIECES_FOLDER = "Meisterwerke"
COMMONS_COLLECTIONS = {
    MASTERPIECES_FOLDER: tuple(MASTERPIECES),
    "Italienische Meister": (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 18, 21, 22, 23, *ITALIAN_ADDITIONS),
}
# Keep artist folders distinct from local albums with the same name.
for _key, _work in COMMONS_WORKS.items():
    for _artist in _work.artist.split(" und "):
        COMMONS_COLLECTIONS.setdefault("@artist:" + _artist, []).append(_key)

# Use one canonical image URL across collections and favorites.
MUSEUM_FOLDERS = {MUSEUM_FOLDER: "cleveland", MET_FOLDER: "met", MASTERPIECES_FOLDER: "commons"}
MUSEUM_NAMES = {"cleveland": "Cleveland Museum of Art", "met": "The Metropolitan Museum of Art"}
NEW_PROVIDERS = {"chicago": "Art Institute of Chicago", "rijks": "Rijksmuseum"}
IIIF_HOSTS = {"chicago": "www.artic.edu", "rijks": "iiif.micr.io"}
CHICAGO_API = "https://api.artic.edu/api/v1/artworks"
RIJKS_API = "https://data.rijksmuseum.nl/search/collection"
CHICAGO_FIELDS = "id,title,artist_title,artist_display,date_display,medium_display,is_public_domain,image_id,artwork_type_title"
CHICAGO_TYPES = {"Painting": "Painting", "Drawing": "Drawing and Watercolor", "Print": "Print", "Photograph": "Photograph"}
IIIF_HEADERS = {"User-Agent": "frame.AI/1.0 (https://github.com/christianspuller/frame-ai-local)", "Accept": "application/ld+json, application/json"}


MUSEUM_NAMES.update(NEW_PROVIDERS)
MUSEUM_FOLDERS.update({label: source for source, label in NEW_PROVIDERS.items()})
# Local only serves photos from the configured directory.
MUSEUM_FOLDERS.clear()
MUSEUM_NAMES.clear()
COMMONS_COLLECTIONS.clear()
ART_SOURCES = set()
MUSEUM_API = "https://openaccess-api.clevelandart.org/api/artworks/"
MUSEUM_CDN = "openaccess-cdn.clevelandart.org"
MET_API = "https://collectionapi.metmuseum.org/public/collection/"
MET_IMAGE_HOSTS = ("images.metmuseum.org", "images2.metmuseum.org")
MET_QUERIES = {
    "Painting": {"departmentId": 11},
    "Drawing": {"departmentId": 9, "medium": "Drawings"},
    "Print": {"departmentId": 9, "medium": "Prints"},
    "Photograph": {"departmentId": 19},
}
MUSEUM_HEADERS = {"User-Agent": "frame.AI/1.0 (museum art display)"}
MUSEUM_PAGE_SIZE = 100
MUSEUM_TYPES = {"Painting", "Drawing", "Print", "Photograph"}
DEFAULT_MUSEUM_TYPES = "Painting"
MET_SEARCH_MEDIA = {
    "Painting": "Paintings", "Drawing": "Drawings", "Print": "Prints", "Photograph": "Photographs",
}

try:
    from PIL import Image, ImageOps, IptcImagePlugin
except ImportError:
    Image = ImageOps = IptcImagePlugin = None


@dataclass(frozen=True)
class MuseumWork:
    source: str
    object_id: int


def museum_revision(artwork, source="cleveland"):
    return hashlib.sha256(f"{source}:{artwork}".encode()).hexdigest()


@lru_cache(maxsize=128)
def museum_artwork(artwork_id, _hour):
    with urlopen(Request(MUSEUM_API + str(artwork_id), headers=MUSEUM_HEADERS), timeout=5) as response:
        artwork = json.loads(response.read(512 * 1024))["data"]
    if artwork["share_license_status"] != "CC0":
        raise ValueError("Unexpected Cleveland artwork license")
    return artwork


def museum_caption(artwork):
    creators = [
        creator for creator in (artwork.get("creators") or [])
        if creator.get("description")
    ]
    credited = [creator for creator in creators if creator.get("use_in_caption") is True]
    artists = [
        re.sub(r"\s+\([^()]*\b\d{3,4}\b[^()]*\)$", "", creator["description"])
        for creator in (credited or creators)
    ]
    return {
        "title": artwork.get("title"),
        "artist": ", ".join(artists),
        "date": artwork.get("creation_date"),
        "technique": artwork.get("technique"),
    }


@lru_cache(maxsize=384)
def met_object(artwork_id, _hour):
    try:
        with urlopen(Request(f"{MET_API}v1/objects/{artwork_id}", headers=MUSEUM_HEADERS), timeout=4) as response:
            return json.loads(response.read(512 * 1024))
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def met_image_urls(artwork):
    if not artwork or artwork.get("isPublicDomain") is not True:
        return []
    return [
        url for key in ("primaryImage", "primaryImageSmall")
        if (url := artwork.get(key)) and valid_museum_image_url(url, MET_IMAGE_HOSTS)
    ]


def valid_museum_image_url(url, hosts):
    address = urlsplit(url)
    return address.scheme == "https" and address.netloc in hosts and address.path.lower().endswith((".jpg", ".jpeg"))


@lru_cache(maxsize=128)
def met_type_page(kind, offset, limit, _hour):
    query = urlencode({**MET_QUERIES[kind], "hasImages": "true", "offset": offset, "limit": limit})
    with urlopen(Request(MET_API + "v1.1/search?" + query, headers=MUSEUM_HEADERS), timeout=4) as response:
        page = json.loads(response.read(128 * 1024))
    ids = tuple(object_id for object_id in (page.get("objectIDs") or [])
                if type(object_id) is int and 0 < object_id < 10**9)
    return ids, min(page["total"], 10000)


def met_catalog(offset, kinds):
    limit = 24 // len(kinds)
    hour = int(time.time() // 3600)
    if offset + limit > 10000:
        offset = 0
    with ThreadPoolExecutor(max_workers=len(kinds)) as executor:
        pages = list(executor.map(lambda kind: met_type_page(kind, offset, limit, hour), kinds))
    images = {museum_revision(object_id, "met"): object_id for ids, _ in pages for object_id in ids}
    total = max(count for _, count in pages)
    following = offset + limit
    return images, offset, following if following < total and following + limit <= 10000 else 0


def provider_json(url):
    with urlopen(Request(url, headers=IIIF_HEADERS), timeout=6) as response:
        return json.loads(response.read(4 * 1024 * 1024))


def chicago_page(kinds, page=1, artist=None, term=None, limit=50):
    filters = [{"term": {"is_public_domain": True}}, {"exists": {"field": "image_id"}},
               {"terms": {"artwork_type_title.keyword": [CHICAGO_TYPES[k] for k in kinds]}}]
    if artist:
        filters.append({"match_phrase": {"artist_title": artist}})
    if term:
        filters.append({"match": {"title": {"query": term, "operator": "and"}}})
    params = dict(query={"bool": {"filter": filters}}, fields=CHICAGO_FIELDS.split(","),
                  page=page, limit=limit)
    return provider_json(CHICAGO_API + "/search?" + urlencode({"params": json.dumps(params, separators=(",", ":"))}))


def rijks_page(kind, token=None, artist=None, term=None):
    params = dict(type=kind.lower(), imageAvailable="true")
    if artist:
        params["creator"] = artist
    if term:
        params["title"] = term
    if token:
        params["pageToken"] = token
    data = provider_json(RIJKS_API + "?" + urlencode(params))
    ids = []
    for item in data["orderedItems"]:
        match = re.fullmatch(r"https://id\.rijksmuseum\.nl/([1-9]\d{0,8})", item["id"])
        if match:
            ids.append(int(match[1]))
    following = (data.get("next") or {}).get("id", "")
    return ids, parse_qs(urlsplit(following).query).get("pageToken", [None])[0]


def linked_text(nodes):
    texts = [n for n in nodes if n.get("content")]
    return next((n["content"] for n in texts if any(lang.get("id","").endswith("/300388277")
                 for lang in n.get("language", []))), texts[0]["content"] if texts else "")


def chicago_record(row):
    image = row.get("image_id") or ""
    if row.get("is_public_domain") is not True or not re.fullmatch(r"[a-zA-Z0-9-]+", image):
        return None
    return dict(image=image, title=row.get("title"), artist=row.get("artist_title") or
                (row.get("artist_display") or "").split("\n")[0], date=row.get("date_display"),
                technique=row.get("medium_display"), museum=NEW_PROVIDERS["chicago"])


def rijks_record(row):
    image = None
    for subject in row.get("subject_of", []):
        for obj in subject.get("digitally_carried_by", []):
            if not any(re.fullmatch(r"https?://creativecommons.org/publicdomain/(mark|zero)/1.0/?",
                                    r.get("content", "")) for r in obj.get("referred_to_by", [])):
                continue
            for point in obj.get("access_point", []):
                match = re.fullmatch(r"https://iiif\.micr\.io/([A-Za-z0-9_-]+)/full/[^/]+/0/default.jpg", point["id"])
                if match:
                    image = match[1]
                    break
            if image:
                break
        if image:
            break
    if not image:
        return None
    production = row.get("produced_by") or {}
    artists = {}
    for part in production.get("part") or [production]:
        for person in part.get("carried_out_by", []):
            names = person.get("notation", [])
            name = next((n["@value"] for n in names if n.get("@language") == "en"),
                        names[0]["@value"] if names else "")
            if name:
                artists[name] = next((p["id"] for p in person.get("equivalent", []) if "wikidata.org/" in p["id"]), "")
    return dict(image=image, title=linked_text([n for n in row.get("identified_by", []) if n["type"]=="Name"]),
                artist=", ".join(artists), creators=artists, number=next((n["content"] for n in row.get("identified_by", [])
                if n.get("type") == "Identifier" and n.get("content")), ""),
                date=linked_text((production.get("timespan") or {}).get("identified_by", [])),
                technique=linked_text([n for n in row.get("referred_to_by", []) if any(t.get("id","").endswith("/300435429")
                                       for t in n.get("classified_as", []))]), museum=NEW_PROVIDERS["rijks"])


@lru_cache(maxsize=1024)
def iiif_record(source, key, hour):
    if source == "chicago":
        return chicago_record(provider_json(f"{CHICAGO_API}/{key}?fields={CHICAGO_FIELDS}")["data"])
    return rijks_record(provider_json(f"https://id.rijksmuseum.nl/{key}"))


def iiif_artist_works(source, name):
    term = ARTIST_NAMES.get(name, (name,))[0]
    if source == "chicago":
        page = 1
        while True:
            data = chicago_page(["Painting"], page, artist=term)
            for row in data["data"]:
                if (row.get("artwork_type_title") == "Painting" and chicago_record(row)
                        and artist_matches(name, row.get("artist_title"))):
                    yield row["id"], row["title"]
            if page >= data["pagination"]["total_pages"] or not data["data"]:
                return
            page += 1
    else:
        token = None
        hour = int(time.time() // 3600)
        while True:
            ids, following = rijks_page("Painting", token, artist=term)
            for key in ids:
                record = iiif_record("rijks", key, hour)
                if record and any(artist_matches(name, n, q) for n,q in record["creators"].items()):
                    yield key, record["number"] + " " + record["title"]
            if not following or token == following:
                return
            token = following


@lru_cache(maxsize=256)
def chicago_commons_url(key, hour):
    query = urlencode(dict(action="query", format="json", formatversion=2,
                           generator="search", gsrnamespace=6, gsrlimit=4,
                           gsrsearch=f'insource:"artic.edu/artworks/{key}"',
                           prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=1920,
                           iiextmetadatafilter="LicenseShortName|Credit"))
    result = provider_json("https://commons.wikimedia.org/w/api.php?" + query)
    for page in result.get("query", {}).get("pages", []):
        for info in page.get("imageinfo", []):
            meta = info.get("extmetadata", {})
            credit = meta.get("Credit", {}).get("value", "")
            if (meta.get("LicenseShortName", {}).get("value") in ("Public domain", "CC0")
                    and re.search(rf'https?://(?:www\.)?artic\.edu/artworks/{key}(?:[/"< ?]|$)', credit)):
                url = (info.get("thumburl") or info.get("url") or "").split("?")[0]
                if valid_museum_image_url(url, COMMONS_HOSTS):
                    return url
    return None


def iiif_urls(work, variant, hour):
    row = iiif_record(work.source, work.object_id, hour)
    if not row:
        return
    if work.source == "chicago":
        size = 843 if variant == "web" else 1686
        yield f"https://www.artic.edu/iiif/2/{row['image']}/full/{size},/0/default.jpg"
        fallback = chicago_commons_url(work.object_id, hour)
        if fallback:
            yield fallback
    else:
        for size in ([800, 1920] if variant == "web" else [1920, 800]):
            yield f"https://iiif.micr.io/{row['image']}/full/{size},/0/default.jpg"


@lru_cache(maxsize=512)
def rijks_list(kind, term, token, hour):
    return rijks_page(kind, token, term=term)


def rijks_ids(kind, term, offset, hour):
    token = None
    for index in range(offset // 100 + 1):
        ids, token = rijks_list(kind, term, token, hour)
        if not token and index < offset // 100:
            return [], None
    return ids, token


def provider_results(source, kinds, offset=0, term=None, limit=12, title_pattern=None):
    hour = int(time.time() // 3600)
    works = []
    more = False
    if source == "chicago":
        data = chicago_page(kinds, offset // limit + 1, term=term, limit=limit)
        more = offset + limit < min(10000, data["pagination"]["total"])
        for row in data["data"]:
            if (row.get("artwork_type_title") in [CHICAGO_TYPES[k] for k in kinds]
                    and chicago_record(row) and (not title_pattern or title_pattern.search(row["title"]))):
                works.append(MuseumWork(source, row["id"]))
    else:
        ids = []
        size = max(1, limit // len(kinds))
        for kind in kinds:
            page, token = rijks_ids(kind, term, offset, hour)
            index = offset % 100
            # Spread each group across the page, avoiding runs of restricted works.
            if term or len(page) < 100:
                ids.extend(page[index:index+size])
            else:
                ids.extend(page[index // size::100 // size])
            more |= bool(token) or index + size < len(page)
        def resolve(key):
            try:
                row = iiif_record("rijks", key, hour)
                if row and (not title_pattern or title_pattern.search(row["title"])):
                    return MuseumWork("rijks", key)
            except ART_ERRORS:
                pass
            return None
        with ThreadPoolExecutor(max_workers=4) as readers:
            works = list(filter(None, readers.map(resolve, ids)))
    return works, more


@lru_cache(maxsize=128)
def provider_catalog(source, offset, kinds, hour):
    size = 10 if len(kinds) < 3 else 4
    works, more = provider_results(source, kinds, offset, limit=size * len(kinds))
    step = size if source == "rijks" else size * len(kinds)
    return {museum_revision(w.object_id, source): w for w in works}, offset + step if more else 0


def artwork_caption(work):
    if work.source in NEW_PROVIDERS:
        row = iiif_record(work.source, work.object_id, int(time.time() // 3600))
        if not row:
            raise ValueError("No open image")
        return {key: row.get(key) for key in ("title", "artist", "date", "technique", "museum")}
    if work.source == "commons":
        item = COMMONS_WORKS[work.object_id]
        return dict(title=item.title, artist=item.artist, date=item.date,
                    technique=item.technique, museum=item.museum, source="Wikimedia Commons")
    hour = int(time.time() // 3600)
    if work.source == "cleveland":
        caption = museum_caption(museum_artwork(work.object_id, hour))
    else:
        artwork = met_object(work.object_id, hour)
        if not met_image_urls(artwork):
            raise ValueError("Met image not available under Open Access")
        caption = {
            "title": artwork.get("title"),
            "artist": artwork.get("artistDisplayName") or artwork.get("culture"),
            "date": artwork.get("objectDate"),
            "technique": artwork.get("medium"),
        }
    return {**caption, "museum": MUSEUM_NAMES[work.source]}


@lru_cache(maxsize=64)
def museum_type_page(kind, offset, limit, _hour):
    query = urlencode({
        "cc0": "1", "has_image": 1, "type": kind, "skip": offset, "limit": limit,
        "orderby": "accession_number_sortable asc", "fields": "id,share_license_status",
    })
    with urlopen(Request(MUSEUM_API + "?" + query, headers=MUSEUM_HEADERS), timeout=8) as response:
        page = json.loads(response.read(512 * 1024))
    artworks = {
        museum_revision(item["id"]): item["id"] for item in page["data"]
        if item.get("share_license_status") == "CC0"
    }
    return artworks, page["info"]["total"]


def museum_catalog(offset, kinds):
    limit = MUSEUM_PAGE_SIZE // len(kinds)
    hour = int(time.time() // 3600)
    if len(kinds) == 1:
        artworks, total = museum_type_page(kinds[0], offset, limit, hour)
    else:
        with ThreadPoolExecutor(max_workers=len(kinds)) as executor:
            pages = list(executor.map(lambda kind: museum_type_page(kind, offset, limit, hour), kinds))
        artworks = {revision: artwork for page, _ in pages for revision, artwork in page.items()}
        total = max(count for _, count in pages)
    return artworks, offset + limit if offset + limit < total else 0


def museum_search_preset(query):
    name = query.casefold()
    if name in {"weihnachten", "weihnachtliche kunst", "christmas"}:
        return CHRISTMAS_TERMS, CHRISTMAS_TITLE
    if name == "winterlandschaften":
        return WINTER_TERMS, WINTER_TITLE
    return None


def museum_search_terms(query):
    name = query.casefold()
    related = MUSEUM_MOTIFS_BY_NAME.get(name) or MUSEUM_MOTIFS_BY_ENGLISH_NAME.get(name)
    if related is None:
        def translate_word(match):
            word = match[0]
            terms = MUSEUM_MOTIFS_BY_NAME.get(word.casefold())
            return terms[0] if terms else word

        related = (re.sub(r"[^\W\d_]+", translate_word, query),)
    if any(term.casefold() == name for term in related):
        return related
    return (*related, query)


@lru_cache(maxsize=128)
def museum_search_source(source, query, kinds, _slot):
    hour = int(time.time() // 3600)
    terms, title_pattern = museum_search_preset(query) or (museum_search_terms(query), None)
    if source in NEW_PROVIDERS:
        def search_term(term):
            try:
                return provider_results(source, kinds, term=term, limit=8 if source == "rijks" else 12,
                                        title_pattern=title_pattern)[0]
            except ART_ERRORS:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            groups = list(pool.map(search_term, terms))
        if all(group is None for group in groups):
            raise OSError("Museum search unavailable")
        return list(dict.fromkeys(w for group in groups if group for w in group))
    searches = [(term, kind) for term in terms for kind in kinds]
    limit = 12 // len(kinds)

    is_met = source == "met"
    def find_candidates(search):
        term, kind = search
        options = {"q": term, "limit": limit}
        endpoint = MET_API + "v1.1/search" if is_met else MUSEUM_API
        if is_met:
            options.update(hasImages="true", medium=MET_SEARCH_MEDIA[kind])
        else:
            options.update(cc0=1, has_image=1, type=kind, fields="id,title,type,share_license_status")
        try:
            with urlopen(Request(endpoint + "?" + urlencode(options), headers=MUSEUM_HEADERS), timeout=5) as response:
                data = json.loads(response.read(256 * 1024))
            if is_met:
                return {object_id: None for object_id in (data.get("objectIDs") or [])[:limit]
                        if type(object_id) is int and 0 < object_id < 10**9}
            return {item["id"]: item.get("title") or "" for item in data["data"]
                    if item.get("share_license_status") == "CC0" and item.get("type") == kind}
        except (OSError, HTTPException, ValueError, TypeError, KeyError):
            return None

    with ThreadPoolExecutor(max_workers=min(4, len(searches))) as executor:
        pages = list(executor.map(find_candidates, searches))
    if all(page is None for page in pages):
        raise OSError("Museum search unavailable")
    found = {object_id: title for page in pages if page is not None for object_id, title in page.items()}
    if is_met and found:
        classifications = {MET_SEARCH_MEDIA[kind].casefold() for kind in kinds}

        def open_title(object_id):
            try:
                artwork = met_object(object_id, hour)
                if met_image_urls(artwork):
                    classification = re.split(r"\s*[-–—]\s*", artwork.get("classification") or "", maxsplit=1)[0]
                    if classification.strip().casefold() in classifications:
                        return artwork.get("title") or ""
            except (OSError, HTTPException, ValueError, TypeError, KeyError):
                pass
            return None

        with ThreadPoolExecutor(max_workers=6) as executor:
            found = dict(zip(found, executor.map(open_title, found)))
    return [
        MuseumWork(source, object_id) for object_id, title in found.items()
        if title is not None and (title_pattern is None or title_pattern.search(title))
    ]


@lru_cache(maxsize=32)
def museum_search(query, kinds, _slot):
    def search_source(source):
        try:
            # Cache successful museum results for five minutes and outages for one short polling window.
            return museum_search_source(source, query, kinds, _slot // 10), False
        except ART_ERRORS:
            return [], True

    with ThreadPoolExecutor(max_workers=len(MUSEUM_NAMES)) as executor:
        results = list(executor.map(search_source, MUSEUM_NAMES))
    works = {museum_revision(work.object_id, work.source): work for group, _ in results for work in group}
    unavailable = [MUSEUM_NAMES[source] for source, (_, failed) in zip(MUSEUM_NAMES, results) if failed]
    if len(unavailable) == len(MUSEUM_NAMES):
        raise OSError("Museum search unavailable")
    return works, unavailable


# The museum APIs index some painters under English or longer names.
ARTIST_IDS = {'Albrecht Dürer': 'Q5580',
 'Alexandre Cabanel': 'Q310437',
 'Arnold Böcklin': 'Q123071',
 'Artemisia Gentileschi': 'Q212657',
 'Canaletto': 'Q182664',
 'Caravaggio': 'Q42207',
 'Carel Fabritius': 'Q352954',
 'Caspar David Friedrich': 'Q104884',
 'Claude Monet': 'Q296',
 'Diego Velázquez': 'Q297',
 'Edgar Degas': 'Q46373',
 'Edvard Munch': 'Q41406',
 'El Greco': 'Q301',
 'Emanuel Leutze': 'Q452321',
 'Eugène Delacroix': 'Q33477',
 'Francesco Hayez': 'Q223725',
 'Francisco de Goya': 'Q5432',
 'Frederic Leighton': 'Q160252',
 'Georges Seurat': 'Q34013',
 'Giorgione': 'Q8459',
 'Giotto di Bondone': 'Q7814',
 'Gustav Klimt': 'Q34661',
 'Gustave Caillebotte': 'Q295144',
 'Gustave Courbet': 'Q34618',
 'Hans Holbein d. J.': 'Q48319',
 'Henri Rousseau': 'Q156386',
 'Hieronymus Bosch': 'Q130531',
 'J. M. W. Turner': 'Q159758',
 'Jacques-Louis David': 'Q83155',
 'James McNeill Whistler': 'Q203643',
 'Jan van Eyck': 'Q102272',
 'Jean-Auguste-Dominique Ingres': 'Q23380',
 'Jean-François Millet': 'Q148458',
 'Jean-Honoré Fragonard': 'Q127171',
 'Johannes Vermeer': 'Q41264',
 'John Constable': 'Q159297',
 'John Everett Millais': 'Q159606',
 'John William Waterhouse': 'Q212754',
 'Karl Brjullow': 'Q4768',
 'Leonardo da Vinci': 'Q762',
 'Masaccio': 'Q5811',
 'Michelangelo': 'Q5592',
 'Paolo Uccello': 'Q192488',
 'Paolo Veronese': 'Q9440',
 'Paul Cézanne': 'Q35548',
 'Paul Gauguin': 'Q37693',
 'Piero della Francesca': 'Q5822',
 'Pierre-Auguste Renoir': 'Q39931',
 'Pieter Bruegel d. Ä.': 'Q43270',
 'Raffael': 'Q5597',
 'Rembrandt van Rijn': 'Q5598',
 'Rosa Bonheur': 'Q241732',
 'Sandro Botticelli': 'Q5669',
 'Thomas Eakins': 'Q214905',
 'Théodore Géricault': 'Q184212',
 'Tizian': 'Q47551',
 'Vincent van Gogh': 'Q5582',
 'Édouard Manet': 'Q40599'}
# CC0 MetObjects.csv, revision 80a36c9f1ee744fc. The image endpoint still
# checks the live public-domain flag and URL before serving any object.
MET_OPEN_PAINTINGS = {'Albrecht Dürer': (436243, 436244, 436245, 438844),
 'Alexandre Cabanel': (435829, 435830, 435831, 435832),
 'Arnold Böcklin': (435683, 435684),
 'Artemisia Gentileschi': (436453,),
 'Canaletto': (435839, 438100, 438101, 438102, 438103, 438105, 438106, 782303),
 'Caravaggio': (435844, 437986),
 'Caspar David Friedrich': (438417,),
 'Diego Velázquez': (437869, 437870, 437871, 437873, 437874, 437875),
 'Edgar Degas': (436120, 436121, 436122, 436123, 436138, 436139, 436140, 436141, 436144, 436145, 436149,
                 436150, 436152, 436153, 436162, 436168, 436174, 438156, 438817, 438857, 459098,
                 782304),
 'El Greco': (436570, 436571, 436572, 436573, 436574, 436575, 436576, 459087, 459088),
 'Eugène Delacroix': (436175, 436176, 436177, 436178, 436179, 436180, 438110, 438814, 439631, 747559),
 'Francisco de Goya': (436541, 436542, 436543, 436544, 436545, 436546, 436547, 436548, 436551, 436554,
                       459090),
 'Frederic Leighton': (436868, 436869, 847023, 847024),
 'Georges Seurat': (437654, 437655, 437656, 437657, 437658, 437659, 438015, 438123, 459116, 459117),
 'Giotto di Bondone': (436504,),
 'Gustav Klimt': (436819, 436820),
 'Gustave Caillebotte': (671456,),
 'Gustave Courbet': (436000, 436001, 436002, 436003, 436004, 436005, 436006, 436007, 436008, 436009,
                     436010, 436011, 436012, 436013, 436014, 436015, 436016, 436017, 436018, 436019,
                     436020, 436021, 436022, 436023, 436024, 436025, 438820, 848137),
 'Hans Holbein d. J.': (436657, 436658, 436659, 436660, 459080),
 'Henri Rousseau': (437512, 438822),
 'Hieronymus Bosch': (435724,),
 'J. M. W. Turner': (437852, 437853, 437854),
 'Jacques-Louis David': (436105, 436106, 436107),
 'Jan van Eyck': (436282,),
 'Jean-Auguste-Dominique Ingres': (436703, 436704, 436705, 436706, 436707, 436708, 438434, 438818,
                                   459105, 459106),
 'Jean-François Millet': (437094, 437095, 437096, 437097, 437098, 437099, 438616),
 'Jean-Honoré Fragonard': (436319, 436320, 436321, 436322, 436323, 436324, 436325, 436326, 436327),
 'Johannes Vermeer': (437877, 437878, 437879, 437880, 437881),
 'John Constable': (435921, 435922, 435923),
 'John Everett Millais': (437092,),
 'Paolo Uccello': (438028,),
 'Paolo Veronese': (437889, 437890, 437891, 438134),
 'Paul Cézanne': (435866, 435867, 435868, 435869, 435870, 435871, 435872, 435873, 435874, 435875,
                  435876, 435877, 435878, 435879, 435880, 435881, 435882, 435883, 435884, 435885,
                  437989, 437990, 438136, 459092),
 'Paul Gauguin': (436446, 436448, 436449, 436451, 437999, 438000, 438001, 438821, 459100),
 'Pierre-Auguste Renoir': (437424, 437425, 437426, 437427, 437428, 437429, 437430, 437431, 437432,
                           437433, 437434, 437436, 437437, 437438, 437439, 438010, 438011, 438012,
                           438013, 438014, 438815, 441104, 459109, 459110, 459111, 459112, 459113),
 'Pieter Bruegel d. Ä.': (435809,),
 'Raffael': (437371, 437372),
 'Rembrandt van Rijn': (437385, 437386, 437387, 437388, 437389, 437390, 437391, 437392, 437393, 437394,
                        437395, 437396, 437397, 437398, 437399, 437400, 437401, 437402, 437417,
                        459082),
 'Rosa Bonheur': (435702, 435703, 435704),
 'Sandro Botticelli': (435728, 435729, 435730, 459016),
 'Théodore Géricault': (436454, 436455, 438113, 441226, 854370),
 'Tizian': (437823, 437824, 437825, 437826, 437827),
 'Vincent van Gogh': (436524, 436525, 436526, 436527, 436528, 436529, 436530, 436531, 436532, 436533,
                      436534, 436535, 436536, 437980, 437984, 437998, 438722, 459123),
 'Édouard Manet': (436944, 436945, 436946, 436947, 436948, 436949, 436950, 436951, 436952, 436954,
                   436955, 436956, 436957, 436960, 436961, 436963, 436964, 436965, 438002, 438144,
                   438819)}
ARTIST_NAMES = {
    "Sandro Botticelli": ("Botticelli", "Sandro Botticelli"),
    "John Everett Millais": ("John Everett Millais", "Sir John Everett Millais"),
    "Raffael": ("Raphael", "Raffaello Sanzio"),
    "Tizian": ("Titian", "Tiziano Vecellio"),
    "Pieter Bruegel d. Ä.": ("Pieter Bruegel the Elder", "Pieter Bruegel"),
    "Hans Holbein d. J.": ("Hans Holbein the Younger", "Hans Holbein"),
    "Rembrandt van Rijn": ("Rembrandt", "Rembrandt Harmensz. van Rijn"),
    "J. M. W. Turner": ("Joseph Mallord William Turner", "J. M. W. Turner"),
    "James McNeill Whistler": ("James McNeill Whistler", "James Abbott McNeill Whistler"),
    "Karl Brjullow": ("Karl Bryullov", "Karl Briullov"),
    "Giotto di Bondone": ("Giotto", "Giotto di Bondone"),
    "Francisco de Goya": ("Francisco de Goya", "Francisco de Goya y Lucientes"),
    "Johannes Vermeer": ("Johannes Vermeer", "Jan Vermeer"),
    "Pierre-Auguste Renoir": ("Auguste Renoir", "Pierre-Auguste Renoir"),
    "Frederic Leighton": ("Frederic Leighton", "Lord Frederic Leighton"),
    "Diego Velázquez": ("Diego Velázquez", "Diego Rodríguez de Silva y Velázquez"),
    "Caravaggio": ("Caravaggio", "Michelangelo Merisi da Caravaggio"),
    "Canaletto": ("Canaletto", "Giovanni Antonio Canal"),
}
# The same paintings have permanent Commons favorites. Keep their existing IDs.
COMMONS_EQUIVALENTS = {
    MuseumWork("chicago", 14655): 76, MuseumWork("chicago", 20684): 83,
    MuseumWork("chicago", 27992): 84, MuseumWork("rijks", 200107928): 25,
    MuseumWork("rijks", 200108369): 29,
    MuseumWork("met", 436535): 66, MuseumWork("cleveland", 125249): 67,
    MuseumWork("met", 435702): 98, MuseumWork("met", 11417): 107,
}
ART_ERRORS = (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError)


def artist_name(value):
    text = unicodedata.normalize("NFKD", value or "").casefold()
    return "".join(c for c in text if c.isalnum())


def artist_matches(name, candidate, wikidata=None):
    ids = re.findall(r"\bQ\d+\b", wikidata or "")
    if ids:
        return ARTIST_IDS[name] in ids
    candidate = re.split(r"\s*\(", candidate or "", 1)[0]
    return any(artist_name(candidate) == artist_name(alias)
               for alias in (name, *ARTIST_NAMES.get(name, ())))


def artist_pages(source, term):
    met = source == "met"
    endpoint = MET_API + "v1.1/search" if met else MUSEUM_API
    options = (dict(q=term, artistOrCulture="true", medium="Paintings", hasImages="true", limit=100)
               if met else dict(artists=term, type="Painting", cc0=1, has_image=1, limit=50,
                                fields="id,type,share_license_status,creators,images"))
    offset = 0
    seen = set()
    while True:
        options["offset" if met else "skip"] = offset
        with urlopen(Request(endpoint + "?" + urlencode(options), headers=MUSEUM_HEADERS), timeout=8) as response:
            page = json.loads(response.read(8 * 1024 * 1024))
        rows = (page["objectIDs"] or []) if met else page["data"]
        total = int(page["total"] if met else page["info"]["total"])
        before = len(seen)
        for row in rows:
            key = row if met else row["id"]
            if type(key) is int and 0 < key < 10**9 and key not in seen:
                seen.add(key)
                yield row
        offset += len(rows)
        if offset >= total:
            return
        if len(seen) == before:
            raise OSError("Artist catalog stopped advancing")


def artist_paintings(source, name):
    if source in NEW_PROVIDERS:
        works = set()
        try:
            for key, _ in iiif_artist_works(source, name):
                works.add(MuseumWork(source, key))
        except ART_ERRORS:
            return works, True
        return works, False
    term = ARTIST_NAMES.get(name, (name,))[0]
    catalog = MET_OPEN_PAINTINGS.get(name, ()) if source == "met" else ()
    found = {MuseumWork(source, key) for key in catalog}
    failed = False
    hour = int(time.time() // 3600)

    def check_met(key):
        try:
            item = met_object(key, hour)
            if (met_image_urls(item) and re.match(r"^Paintings?\b", item.get("classification") or "", re.I)
                    and not re.search(r"after|copy|school|follower|workshop|circle|manner|style|studio",
                                      item.get("artistPrefix") or "", re.I)
                    and artist_matches(name, item.get("artistDisplayName"), item.get("artistWikidata_URL"))):
                return key
            return 0
        except ART_ERRORS:
            return None

    try:
        rows = artist_pages(source, term)
        if source == "met":
            with ThreadPoolExecutor(max_workers=4) as readers:
                for key in readers.map(check_met, (key for key in rows if key not in catalog)):
                    if key is None:
                        failed = True
                    elif key:
                        found.add(MuseumWork(source, key))
        else:
            for item in rows:
                if item.get("type") != "Painting" or item.get("share_license_status") != "CC0":
                    continue
                assets = item.get("images") or {}
                if not any(valid_museum_image_url((assets.get(size) or {}).get("url") or "", (MUSEUM_CDN,))
                           and int(assets[size].get("filesize") or 0) <= 12 * 1024 * 1024 for size in ("web", "print")):
                    continue
                for creator in item.get("creators") or ():
                    if (not creator.get("qualifier") and creator.get("role") in ("artist", "painter", None)
                            and any(artist_matches(name, alias) for alias in
                                    (creator.get("name") or creator.get("description"), *(creator.get("alternate_names") or ())))):
                        found.add(MuseumWork(source, item["id"]))
                        break
    except ART_ERRORS:
        failed = True
    return found, failed


# Fixed catalog of 58 artists. A slow provider must not block a TV refresh.
artist_workers = ThreadPoolExecutor(max_workers=4)
artist_lock = threading.Lock()
# Seed the same cache used for playback. Opening the menu needs no museum requests.
CLEVELAND_OPEN_PAINTINGS = {'Alexandre Cabanel': (165425,),
 'Arnold Böcklin': (149665,),
 'Caravaggio': (148758,),
 'Claude Monet': (95272, 125234, 130391, 135382, 136510),
 'Diego Velázquez': (141549,),
 'Edgar Degas': (125104, 135238, 135265),
 'El Greco': (108541, 129386),
 'Eugène Delacroix': (95259, 138369, 140333),
 'Francisco de Goya': (123490, 144588),
 'Frederic Leighton': (153389,),
 'Georges Seurat': (135512,),
 'Gustave Caillebotte': (91231, 167142),
 'Gustave Courbet': (137259, 141168),
 'Hans Holbein d. J.': (145960,),
 'Henri Rousseau': (111470, 126769),
 'J. M. W. Turner': (122351,),
 'Jacques-Louis David': (130163, 138464),
 'James McNeill Whistler': (121261,),
 'Jean-Auguste-Dominique Ingres': (142298,),
 'Jean-François Millet': (146752, 150062),
 'Jean-Honoré Fragonard': (122166,),
 'John Constable': (95253, 147017),
 'Paolo Veronese': (109507, 127572),
 'Paul Cézanne': (115405, 135173, 135185),
 'Paul Gauguin': (123168, 148297, 149410),
 'Pierre-Auguste Renoir': (118159, 120286, 121188, 128364, 135480),
 'Rembrandt van Rijn': (122348, 124089),
 'Rosa Bonheur': (149421, 150015),
 'Sandro Botticelli': (144966,),
 'Thomas Eakins': (151904,),
 'Tizian': (134620,),
 'Vincent van Gogh': (125249, 135299, 135310),
 'Édouard Manet': (119697, 135336)}
CHICAGO_OPEN_PAINTINGS = {'Arnold Böcklin': (110507,),
 'Claude Monet': (4783, 4887, 14598, 14620, 14624, 14630, 14634, 16542, 16544, 16549, 16554, 16560, 16564,
                  16568, 16571, 16579, 16584, 20535, 20545, 20701, 59927, 64818, 81537, 81539, 81540, 81545,
                  81546, 86998, 87088, 97933, 100191, 103139, 111318),
 'Diego Velázquez': (6831, 21934),
 'Edvard Munch': (154235,),
 'El Greco': (65509,),
 'Eugène Delacroix': (81503, 81505, 110663),
 'Georges Seurat': (20199, 27992, 61616),
 'Gustave Caillebotte': (20684, 154121),
 'Gustave Courbet': (3546, 4428, 16490, 27027, 29401, 39554, 93342, 153993),
 'Henri Rousseau': (68433,),
 'J. M. W. Turner': (4796, 109938),
 'Jacques-Louis David': (27307, 88632),
 'James McNeill Whistler': (3551, 8958, 14309, 14317, 56905, 65709, 81572, 81574, 84088, 111478),
 'Jean-Auguste-Dominique Ingres': (111317,),
 'Jean-François Millet': (4776, 81515, 81516, 81519, 81521, 81522, 111646, 111648),
 'Jean-Honoré Fragonard': (93900,),
 'John Constable': (879, 4758, 49651),
 'Paul Cézanne': (14556, 14561, 16487, 45240, 62371, 65811, 109418, 111436, 191564),
 'Paul Gauguin': (8360, 16496, 16648, 19339, 27943, 34461, 60812, 111062, 153797),
 'Pierre-Auguste Renoir': (14647, 14650, 14655, 16600, 16617, 16622, 16629, 25825, 25832, 59944, 81555,
                           81557, 81558, 95654, 100026, 110798),
 'Rembrandt van Rijn': (95998,),
 'Rosa Bonheur': (39542, 93781),
 'Sandro Botticelli': (80526, 80530),
 'Thomas Eakins': (28860, 31285, 72864),
 'Vincent van Gogh': (14586, 27949, 27954, 28560, 28862, 64957, 79349, 80607, 109314),
 'Édouard Manet': (8969, 14591, 14594, 16499, 25812, 29392, 44892, 81533, 81535, 95183)}
RIJKS_OPEN_PAINTINGS = {'Carel Fabritius': (20027868,),
 'Claude Monet': (20028474, 200108883),
 'Eugène Delacroix': (200108876,),
 'Francisco de Goya': (200109334,),
 'Gustave Courbet': (20027434, 200108872, 200108873),
 'James McNeill Whistler': (200108886,),
 'Jean-François Millet': (200109074,),
 'Johannes Vermeer': (200108369, 200108370, 200108371, 200108372),
 'Paolo Veronese': (200108375,),
 'Rembrandt van Rijn': (20026156, 200106038, 200107928, 200107929, 200107930, 200107931, 200107934,
                        200107935, 200107936, 200107941, 200107942, 200107944, 200107945, 200107952,
                        200138946, 200639587, 200642954),
 'Sandro Botticelli': (20026722,),
 'Vincent van Gogh': (200109305, 200109794, 200672685, 200672686, 200672687)}
artist_cache = {
    (provider, name): ({MuseumWork(provider, key) for key in ids}, 0, None, False)
    for provider, catalog in (("met", MET_OPEN_PAINTINGS), ("cleveland", CLEVELAND_OPEN_PAINTINGS),
                              ("chicago", CHICAGO_OPEN_PAINTINGS), ("rijks", RIJKS_OPEN_PAINTINGS))
    for name, ids in catalog.items()
}


def additional_paintings(folder, works):
    return [work for work in works if COMMONS_EQUIVALENTS.get(work) not in COMMONS_COLLECTIONS[folder]]


def artist_counts():
    counts = {}
    with artist_lock:
        for name in ARTIST_IDS:
            folder = "@artist:" + name
            works = (work for source in MUSEUM_NAMES
                     for work in artist_cache.get((source, name), ((),))[0])
            counts[folder] = len(COMMONS_COLLECTIONS[folder]) + len(additional_paintings(folder, works))
    return counts


def load_artist(source, name):
    key = source, name
    works, failed = set(), True
    try:
        works, failed = artist_paintings(source, name)
    finally:
        with artist_lock:
            previous = artist_cache[key][0]
            artist_cache[key] = (previous | works if failed else works,
                                 time.monotonic() + (30 if failed else 3600), None, failed)


def artist_catalog(name):
    if name not in ARTIST_IDS:
        return [], [], False
    keys = [(source, name) for source in MUSEUM_NAMES]
    with artist_lock:
        pending = []
        for key in keys:
            works, expires, task, failed = artist_cache.get(key, (set(), 0, None, False))
            if task is None and time.monotonic() >= expires:
                task = artist_workers.submit(load_artist, *key)
                artist_cache[key] = (works, expires, task, failed)
                if not expires:
                    pending.append(task)
    if pending:
        wait(pending, timeout=1.5)
    with artist_lock:
        entries = [artist_cache[key] for key in keys]
    works = set().union(*(entry[0] for entry in entries))
    return sorted(works, key=lambda w: (w.source, w.object_id)), [
        MUSEUM_NAMES[key[0]] for key, entry in zip(keys, entries) if entry[3]
    ], any(entry[2] is not None for entry in entries)


def valid_setting(key, value):
    if not isinstance(value, str):
        return False
    if key in SETTING_VALUES:
        return value in SETTING_VALUES[key]
    if key == "hintergrund":
        return COLOR.fullmatch(value) is not None
    if key == "innenabstand-farbe":
        return COLOR.fullmatch(value) is not None or re.fullmatch(r"(?:image|pastel)-[0-5]", value) is not None
    if key == "ordner":
        return len(value) <= 255 and value not in (".", "..") and "/" not in value and "\x00" not in value
    if key in {"museum-arten", "museum-sucharten"}:
        kinds = value.split(",")
        return len(kinds) == len(set(kinds)) and set(kinds) <= MUSEUM_TYPES
    if key == "museum-motiv":
        return 0 < len(value) <= 100 and value == value.strip() and value.isprintable()
    return False


class SharedControls:
    def __init__(self, path, favorites_path=None, photo_root=None):
        self.path = path
        self.favorites_path = favorites_path
        self.photo_root = photo_root
        self.lock = threading.Lock()
        self.settings = {}
        self.favorites = {}
        self.favorites_version = 0
        self.commands = deque(maxlen=32)
        self.received = deque(maxlen=256)
        self.sequence = 0
        self.epoch = secrets.token_hex(8)
        self.displays = {}
        self.served_images = {}
        self.client_images = {}
        if path and path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.settings = {key: value for key, value in saved.items() if valid_setting(key, value)}
        if favorites_path and favorites_path.exists():
            saved = json.loads(favorites_path.read_text(encoding="utf-8"))
            for item in saved:
                if not isinstance(item, list) or len(item) != 2:
                    continue
                source, object_id = item
                if isinstance(source, str) and source in ART_SOURCES and type(object_id) is int and 0 < object_id < 10**9:
                    self.favorites[MuseumWork(source, object_id)] = None
                elif source == "photo" and isinstance(object_id, str) and photo_root:
                    relative = Path(object_id)
                    if relative.as_posix() == object_id and self.valid_photo_path(relative):
                        self.favorites[photo_root / relative] = None

    def update(self, message):
        request_id = message.get("id")
        changes = message.get("settings", {})
        command = message.get("command")
        if not isinstance(request_id, str) or not CLIENT_ID.fullmatch(request_id):
            raise ValueError("Invalid request ID")
        if not isinstance(changes, dict):
            raise ValueError("Invalid settings")
        initial = message.get("initial") is True
        valid = {key: value for key, value in changes.items() if valid_setting(key, value)}
        if not initial and len(valid) != len(changes):
            raise ValueError("Invalid settings")
        if command is not None and command not in ("previous", "next"):
            raise ValueError("Invalid command")
        with self.lock:
            if request_id in self.received:
                return
            updated = self.settings.copy()
            if initial:
                for key, value in valid.items():
                    updated.setdefault(key, value)
            else:
                updated.update(valid)
            if updated != self.settings:
                if self.path:
                    temporary = self.path.with_suffix(".tmp")
                    temporary.write_text(json.dumps(updated, ensure_ascii=False), encoding="utf-8")
                    temporary.replace(self.path)
                self.settings = updated
            if command is not None:
                self.sequence += 1
                self.commands.append([self.sequence, command])
            self.received.append(request_id)

    def remember_image(self, peer, revision, path):
        with self.lock:
            if len(self.served_images) >= 128 and revision not in self.served_images:
                self.served_images.pop(next(iter(self.served_images)))
            if len(self.client_images) >= 64 and peer not in self.client_images:
                self.client_images.pop(next(iter(self.client_images)))
            self.served_images[revision] = path
            self.client_images[peer] = revision

    @staticmethod
    def valid_photo_path(relative):
        return (not relative.is_absolute() and 1 <= len(relative.parts) <= 2
                and all(part != ".." and not part.startswith(".") and "\x00" not in part
                        and part not in {"@eaDir", "#recycle", FAVORITES_FOLDER} for part in relative.parts)
                and relative.suffix.lower() in IMAGE_TYPES)

    def favorite_images(self):
        with self.lock:
            return tuple(self.favorites)

    def displayed_path(self, revision):
        for _, _, report, path, collage_paths in self.displays.values():
            if report.get("preview") == revision:
                return path
            if revision in collage_paths:
                return collage_paths[revision]
        return None

    def set_favorite(self, message):
        revision = message.get("revision")
        selected = message.get("favorite")
        if not isinstance(revision, str) or not REVISION.fullmatch(revision) or type(selected) is not bool:
            raise ValueError("Invalid favorite")
        with self.lock:
            self.prune_displays()
            image = self.displayed_path(revision) or self.served_images.get(revision)
            if isinstance(image, Path):
                if (self.photo_root is None or not image.is_relative_to(self.photo_root)
                        or not self.valid_photo_path(image.relative_to(self.photo_root))):
                    raise ValueError("Invalid favorite photo")
            elif not isinstance(image, MuseumWork):
                raise ValueError("Favorite must be a served image")
            if selected != (image in self.favorites):
                updated = self.favorites.copy()
                if selected:
                    updated[image] = None
                else:
                    del updated[image]
                if self.favorites_path:
                    items = [[item.source, item.object_id] if isinstance(item, MuseumWork)
                             else ["photo", item.relative_to(self.photo_root).as_posix()]
                             for item in updated]
                    temporary = self.favorites_path.with_suffix(".tmp")
                    temporary.write_text(json.dumps(items), encoding="utf-8")
                    temporary.replace(self.favorites_path)
                self.favorites = updated
                self.favorites_version += 1
            return {"favorite": selected}

    def report(self, message, samsung, peer, catalog=None):
        device = message.get("device")
        if not isinstance(device, str) or not CLIENT_ID.fullmatch(device):
            raise ValueError("Invalid display ID")
        report = {"canNavigate": message.get("canNavigate") is True}
        for key in ("frequent", "diverse"):
            colors = message.get(key)
            # An open display can still report six colors until it reloads.
            if not isinstance(colors, list) or len(colors) > 6 or not all(
                isinstance(color, str) and COLOR.fullmatch(color) for color in colors
            ):
                raise ValueError("Invalid display colors")
            report[key] = colors[:PALETTE_SIZE]
        for key in ("outer", "inner"):
            color = message.get(key)
            if not isinstance(color, str) or not COLOR.fullmatch(color):
                raise ValueError("Invalid display color")
            report[key] = color
        revision = message.get("imageRevision")
        if revision is not None and (not isinstance(revision, str) or not REVISION.fullmatch(revision)):
            raise ValueError("Invalid image revision")
        layout = message.get("collageLayout")
        tiles = message.get("collage", [])
        if (not isinstance(tiles, list) or len(tiles) > 5
                or any(not isinstance(key, str) or not REVISION.fullmatch(key) for key in tiles)
                or len(set(tiles)) != len(tiles)
                or (tiles and (not isinstance(layout, str) or layout not in COLLAGE_LAYOUTS or tiles[0] != revision))):
            raise ValueError("Invalid collage")
        with self.lock:
            self.prune_displays()
            previous = self.displays.get(device)
            if "imageRevision" not in message:
                revision = self.client_images.get(peer)
            path = self.served_images.get(revision)
            artwork = message.get("museumArtwork")
            source = message.get("museumSource", "cleveland")
            if (path is None and type(artwork) is int and 0 < artwork < 10**9
                    and isinstance(source, str) and source in ART_SOURCES and revision == museum_revision(artwork, source)):
                path = MuseumWork(source, artwork)
            if path is None and catalog is not None:
                # The TV can keep its current image across a server restart.
                path = catalog.get(revision)
            if path is not None:
                report["preview"] = revision
                if isinstance(path, MuseumWork):
                    report["museum"] = True
                    report["museumArtwork"] = path.object_id
                    report["museumSource"] = path.source
            collage_paths = {}
            if path is not None and tiles:
                previous_paths = previous[4] if previous else {}
                for key in tiles:
                    tile = path if key == revision else (
                        self.served_images.get(key) or previous_paths.get(key) or (catalog or {}).get(key)
                    )
                    if tile is not None:
                        collage_paths[key] = tile
                report["collage"] = list(collage_paths)
                report["collageLayout"] = layout
        if isinstance(path, Path) and not tiles:
            report["location"] = photo_location(path, revision)
        with self.lock:
            if len(self.displays) < 32 or previous:
                self.displays[device] = (samsung, time.monotonic(), report, path, collage_paths)
            return self.with_favorites(report, path, collage_paths)

    def with_favorites(self, report, path, collage_paths):
        result = dict(report, favorite=path in self.favorites)
        if collage_paths:
            result["collageFavorites"] = [key for key, image in collage_paths.items() if image in self.favorites]
        return result

    def preview(self, key):
        with self.lock:
            self.prune_displays()
            return self.displayed_path(key)

    def prune_displays(self):
        cutoff = time.monotonic() - 8
        self.displays = {key: item for key, item in self.displays.items() if item[1] >= cutoff}

    def snapshot(self, revision=None):
        with self.lock:
            self.prune_displays()
            display = max(self.displays.values(), key=lambda item: item[:2], default=None)
            report = self.with_favorites(*display[2:]) if display else None
            image = (self.displayed_path(revision) or self.served_images.get(revision)) if revision else None
            return {
                "settings": self.settings.copy(),
                "epoch": self.epoch,
                "sequence": self.sequence,
                "commands": list(self.commands),
                "display": report,
                "favorite": image in self.favorites,
                "favoritesVersion": self.favorites_version,
            }


@lru_cache(maxsize=128)
def photo_location(path, _revision):
    if Image is None:
        return ""
    xmp_fields = (
        "{http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/}Location",
        "{http://ns.adobe.com/photoshop/1.0/}City",
        "{http://ns.adobe.com/photoshop/1.0/}Country",
    )
    try:
        with Image.open(path) as source:
            packet = source.info.get("xmp")
            jpeg_prefix = b"http://ns.adobe.com/xap/1.0/\0"
            if not packet:
                packet = next(
                    (data[len(jpeg_prefix):] for tag, data in getattr(source, "applist", ())
                     if tag == "APP1" and data.startswith(jpeg_prefix)),
                    b"",
                )
            if isinstance(packet, str):
                packet = packet.encode()
            values = {}
            if packet and len(packet) <= 65536 and b"\0" not in packet:
                try:
                    root = ElementTree.fromstring(packet)
                    for element in root.iter():
                        values.update({key: value for key, value in element.attrib.items() if key in xmp_fields})
                        if element.tag in xmp_fields and element.text:
                            values[element.tag] = element.text
                except ElementTree.ParseError:
                    pass
            iptc = IptcImagePlugin.getiptcinfo(source) if source.format == "JPEG" else None
            parts = []
            seen = set()
            for key, field in zip(xmp_fields, (92, 90, 101)):
                raw = values.get(key) or (iptc or {}).get((2, field), "")
                if isinstance(raw, bytes):
                    try:
                        raw = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        raw = raw.decode("latin-1")
                if isinstance(raw, str):
                    part = " ".join(raw.split())[:100]
                    if part and part.casefold() not in seen:
                        parts.append(part)
                        seen.add(part.casefold())
            return " · ".join(parts)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return ""


@lru_cache(maxsize=16)
def preview_bytes(path, _revision):
    with Image.open(path) as source:
        source.draft("RGB", (540, 540))
        photo = ImageOps.exif_transpose(source)
        photo.thumbnail((540, 540))
        if photo.mode != "RGB":
            photo = photo.convert("RGB")
        output = io.BytesIO()
        photo.save(output, format="JPEG", quality=76)
        return output.getvalue()


IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
FONT_FILE = Path(__file__).with_name("PoiretOne-Regular.ttf")
FAVICON_FILE = Path(__file__).with_name("favicon.png")

PAGE = """<!doctype html>
<html lang="de" class="cursor-hidden">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>frame.AI Local</title>
<link rel="icon" href="/favicon.png?v=2" type="image/png" sizes="64x64">
<style>
  label[for="museum-folder"], #museum-folder, label[for="artist-folder"], #artist-folder,
  #museum-types, #museum-search-form { display: none !important; }
  @font-face {
    font-family: "Poiret One";
    src: url("/PoiretOne-Regular.ttf") format("truetype");
    font-style: normal;
    font-weight: 400;
    font-display: swap;
  }
  html, body { height: 100%; margin: 0; }
  body { overflow: hidden; }
  body, .remote-preview {
    background-color: #fafafa;
    background-image:
      repeating-linear-gradient(24deg, transparent 0, transparent 3px,
        rgba(76, 76, 76, .028) 4px, transparent 5px),
      repeating-linear-gradient(113deg, transparent 0, transparent 2px,
        rgba(255, 255, 255, .25) 3px, transparent 4px),
      linear-gradient(145deg, rgba(255, 255, 255, .55), rgba(0, 0, 0, .017));
    box-shadow: inset 0 0 4vmin rgba(50, 50, 50, .12);
  }
  body.dark-mat, body.dark-mat .remote-preview {
    background-image:
      repeating-linear-gradient(24deg, transparent 0, transparent 3px,
        rgba(0, 0, 0, .05) 4px, transparent 5px),
      repeating-linear-gradient(113deg, transparent 0, transparent 2px,
        rgba(255, 255, 255, .035) 3px, transparent 4px),
      linear-gradient(145deg, rgba(255, 255, 255, .075), rgba(0, 0, 0, .08));
  }
  body[data-texture="smooth"], body[data-texture="smooth"] .remote-preview { background-image: none; }
  body[data-texture="linen"], body[data-texture="linen"] .remote-preview {
    background-image:
      repeating-linear-gradient(90deg, transparent 0, transparent 2px, rgba(0, 0, 0, .07) 3px,
        rgba(255, 255, 255, .12) 4px, transparent 5px),
      repeating-linear-gradient(0deg, transparent 0, transparent 3px, rgba(0, 0, 0, .06) 4px,
        rgba(255, 255, 255, .1) 5px, transparent 6px);
  }
  body[data-texture="card"], body[data-texture="card"] .remote-preview {
    background-image:
      radial-gradient(ellipse at 30% 35%, rgba(0, 0, 0, .14) 0, transparent 1px),
      radial-gradient(ellipse at 60% 70%, rgba(0, 0, 0, .11) 0, transparent 1.4px),
      radial-gradient(ellipse at 75% 30%, rgba(255, 255, 255, .38) 0, transparent 1.2px);
    background-size: 7px 11px, 13px 9px, 11px 7px;
  }
  main {
    position: absolute; top: 7.125%; right: 6.125%; bottom: 7.125%; left: 6.125%;
    display: flex; justify-content: center; align-items: center;
  }
  body[data-photo-size="classic"] main { top: 9%; right: 8%; bottom: 9%; left: 8%; }
  img {
    position: absolute;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    display: block;
    box-sizing: content-box;
    border: calc(0.8 * var(--frame-unit, 1vmin)) solid;
    border-color: #aaa #ededed #fff #c4c4c4;
    box-shadow: 0 0 0 1px rgba(48, 48, 48, .28),
      0 calc(.35 * var(--frame-unit, 1vmin)) calc(.9 * var(--frame-unit, 1vmin)) rgba(48, 48, 48, .21);
    transition: opacity .8s ease;
  }
  img.faded, .collage-slide.faded { opacity: 0; }
  .collage-slide {
    position: absolute;
    inset: 0;
    display: grid;
    gap: clamp(2px, calc(.9 * var(--frame-unit, 1vmin)), 20px);
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: repeat(2, minmax(0, 1fr));
    transition: opacity .8s ease;
  }
  .collage-tile { position: relative; min-width: 0; min-height: 0; }
  body main .collage-tile > img {
    position: static;
    width: 100%;
    height: 100%;
    min-width: 0;
    min-height: 0;
    box-sizing: border-box;
    transform: none;
    object-fit: cover;
    object-position: center;
    border: 0;
    padding: 0;
    background: transparent;
    box-shadow: none;
  }
  .collage-slide[data-count="1"] { grid-template: "a" minmax(0, 1fr) / minmax(0, 1fr); }
  .collage-slide[data-count="2"] {
    grid-template-areas: "a b";
    grid-template-rows: minmax(0, 1fr);
  }
  .collage-slide[data-count="3"] { grid-template-areas: "a b" "a c"; }
  .collage-slide[data-count="4"] { grid-template-areas: "a b" "c d"; }
  .collage-slide[data-layout="collage-center"][data-count="5"] {
    grid-template: "b a d" minmax(0, 1fr) "c a e" minmax(0, 1fr) / minmax(0, 1fr) minmax(0, 2fr) minmax(0, 1fr);
  }
  .collage-slide[data-layout="collage-mosaic"][data-count="5"] {
    grid-template-areas: "a b b" "a c d" "e e d";
    grid-template-columns: repeat(3, minmax(0, 1fr));
    grid-template-rows: repeat(3, minmax(0, 1fr));
  }
  .collage-slide[data-layout="collage-column"][data-count="4"] {
    grid-template: "a b" minmax(0, 1fr) "a c" minmax(0, 1fr) "a d" minmax(0, 1fr) / minmax(0, 1.65fr) minmax(0, 1fr);
  }
  .collage-slide[data-layout="collage-offset"][data-count="5"] {
    grid-template: "b a d" minmax(0, 2fr) "b a e" minmax(0, 1fr) "c a e" minmax(0, 2fr) / minmax(0, 1.5fr) minmax(0, 1.2fr) minmax(0, 1fr);
  }
  .collage-slide[data-layout="collage-panorama"][data-count="5"] {
    grid-template-areas: "b b c c c" "d d a a a" "e e a a a";
    grid-template-columns: repeat(5, minmax(0, 1fr));
    grid-template-rows: repeat(3, minmax(0, 1fr));
  }
  .collage-tile:nth-child(1) { grid-area: a; }
  .collage-tile:nth-child(2) { grid-area: b; }
  .collage-tile:nth-child(3) { grid-area: c; }
  .collage-tile:nth-child(4) { grid-area: d; }
  .collage-tile:nth-child(5) { grid-area: e; }
  .collage-favorite {
    position: absolute;
    z-index: 2;
    top: 4px;
    right: 4px;
    width: 44px;
    height: 44px;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: rgba(15, 20, 19, .68);
    color: #fff;
    font: 24px/1 system-ui, sans-serif;
    cursor: pointer;
  }
  .collage-slide[aria-hidden="true"] .collage-favorite,
  html.cursor-hidden:not(.keyboard-controls) body:not(.remote) .collage-favorite { visibility: hidden; }
  body[data-edge="thin"] img { border-width: calc(.5 * var(--frame-unit, 1vmin)); }
  body[data-edge="wide"] img { border-width: calc(1.2 * var(--frame-unit, 1vmin)); }
  body[data-edge="none"] img { border-width: 0; box-shadow: none; }
  body[data-edge-light="off"] img { border-color: #b7b7b7; }
  body[data-edge-light="soft"] img { border-color: #b7b7b7 #d4d4d4 #ddd #c4c4c4; }
  body[data-photo-gap="thin"] img, body[data-photo-gap="wide"] img,
  body[data-photo-gap="extra-wide"] img, body[data-photo-gap="extra-wide-2x"] img,
  body[data-photo-gap="extra-wide-4x"] img {
    background-color: #f6f5f2;
  }
  body[data-photo-gap="thin"] img { padding: calc(.9 * var(--frame-unit, 1vmin)); }
  body[data-photo-gap="wide"] img { padding: calc(1.8 * var(--frame-unit, 1vmin)); }
  body[data-photo-gap="extra-wide"] img { padding: calc(2.7 * var(--frame-unit, 1vmin)); }
  body[data-photo-gap="extra-wide-2x"] img { padding: calc(5.4 * var(--frame-unit, 1vmin)); }
  body[data-photo-gap="extra-wide-4x"] img { padding: calc(10.8 * var(--frame-unit, 1vmin)); }
  @media (prefers-reduced-motion: reduce) {
    img { transition: none; }
  }
  p { position: absolute; top: 50%; width: 100%; margin: 0;
      transform: translateY(-50%); text-align: center; color: #555;
      font: 20px system-ui, sans-serif; }
  .credit {
    position: absolute;
    left: 0;
    z-index: 1;
    box-sizing: border-box;
    width: fit-content;
    max-width: 94%;
    margin: calc(.55 * var(--frame-unit, 1vmin)) 0 0;
    padding: calc(.25 * var(--frame-unit, 1vmin)) 0;
    color: #555;
    text-align: left;
    font: 400 11px/1.2 system-ui, sans-serif;
    font-size: clamp(10px, 1.35vmin, 24px);
    pointer-events: none;
  }
  .credit-lines {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    overflow: hidden;
    overflow-wrap: break-word;
  }
  .credit span:empty { display: none; }
  .credit span:not(:empty) ~ span:not(:empty)::before { content: "· "; font-weight: 400; }
  .credit-title { font-weight: 600; }
  .dark-mat .credit, .dark-mat #status { color: #eee; }
  body[data-mat="off"] main { top: 0; right: 0; bottom: 0; left: 0; }
  body[data-mat="off"] img { border: 0; padding: 0; background-color: transparent; box-shadow: none; }
  body[data-mat^="fullscreen-"] main {
    top: 0; right: 0; bottom: 0; left: 0;
    overflow: hidden;
    background: #000;
  }
  body main[data-collage] { background: transparent; }
  body[data-mat^="fullscreen-"] main > img {
    width: 100% !important;
    height: 100% !important;
    border: 0;
    padding: 0;
    background: transparent;
    box-shadow: none;
    object-fit: contain;
    object-position: center;
  }
  body[data-mat="fullscreen-cover"] main > img { object-fit: cover; }
  body[data-mat^="fullscreen-"] .credit {
    top: auto !important;
    bottom: calc(1 * var(--frame-unit, 1vmin));
  }
  body[data-mat^="fullscreen-"] #status { color: #eee; }
  .credit.over-image, body[data-mat^="fullscreen-"] .credit {
    color: #fff;
    background: rgba(15, 15, 15, .66);
    border-radius: 3px;
    padding-inline: calc(.6 * var(--frame-unit, 1vmin));
  }
  .image-navigation {
    --nav-icon-size: clamp(44px, 9vmin, 88px);
    position: absolute;
    z-index: 1;
    top: 50%;
    left: 50%;
    display: flex;
    min-width: calc(var(--nav-icon-size) * 3.2);
    transform: translate(-50%, -50%);
    transition: opacity .16s ease;
  }
  html.cursor-hidden:not(.keyboard-controls) body:not(.remote) .image-navigation {
    opacity: 0;
    pointer-events: none;
  }
  .image-navigation[hidden] { display: none; }
  .image-navigation button {
    display: flex;
    flex: 1;
    min-width: 0;
    align-items: center;
    justify-content: center;
    margin: 0;
    padding: 0;
    border: 0;
    background: transparent;
    color: #fff;
    cursor: pointer;
  }
  .image-navigation button:disabled { color: rgba(255, 255, 255, .55); cursor: default; }
  .image-navigation button:focus { outline: none; }
  .image-navigation-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: var(--nav-icon-size);
    max-width: 94%;
    height: var(--nav-icon-size);
    border-radius: 50%;
    background: rgba(15, 20, 19, .68);
  }
  .remote-preview .image-navigation {
    --nav-icon-size: clamp(44px, calc(16 * var(--frame-unit)), 52px);
    width: 100%;
    height: 100%;
  }
  .image-navigation button:focus-visible .image-navigation-icon { color: #ffe189; }
  .image-navigation-icon::before { content: ""; display: block; }
  .image-navigation [data-direction] .image-navigation-icon::before {
    width: calc(var(--nav-icon-size) * .22);
    height: calc(var(--nav-icon-size) * .22);
    border: solid currentColor;
    border-width: 0 calc(var(--nav-icon-size) * .045) calc(var(--nav-icon-size) * .045) 0;
    transform: translateX(-3px) rotate(-45deg);
  }
  .image-navigation [data-direction="previous"] .image-navigation-icon::before {
    transform: translateX(3px) rotate(135deg);
  }
  .image-navigation [data-playing="false"] .image-navigation-icon::before {
    margin-left: 5px;
    border: solid transparent;
    border-width: calc(var(--nav-icon-size) * .15) 0 calc(var(--nav-icon-size) * .15) calc(var(--nav-icon-size) * .23);
    border-left-color: currentColor;
  }
  .image-navigation [data-playing="true"] .image-navigation-icon::before {
    box-sizing: border-box;
    width: calc(var(--nav-icon-size) * .23);
    height: calc(var(--nav-icon-size) * .28);
    border: solid currentColor;
    border-width: 0 calc(var(--nav-icon-size) * .068);
  }
  .color-menu {
    position: fixed;
    z-index: 2;
    top: 16px;
    right: 16px;
    width: 340px;
    max-width: calc(100% - 32px);
    max-height: calc(100% - 32px);
    overflow-y: auto;
    box-sizing: border-box;
    padding: 10px 12px;
    background: #fff;
    color: #222;
    border: 1px solid #d6d6d6;
    border-radius: 9px;
    box-shadow: 0 3px 14px rgba(0, 0, 0, .16);
    font: 15px/1.3 system-ui, sans-serif;
  }
  .menu-row {
    display: grid;
    grid-template-columns: 7.5em minmax(0, 1fr);
    align-items: center;
    column-gap: 8px;
  }
  .menu-section + .menu-section {
    margin-top: 10px;
    padding-top: 9px;
    border-top: 1px solid #e1e1e1;
  }
  .menu-section h2 { margin: 0 0 6px; font-size: inherit; font-weight: 600; }
  .menu-row + .menu-row { margin-top: 6px; }
  .menu-row select {
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
    padding: 5px 34px 5px 10px;
    color: #222;
    -webkit-appearance: none;
    appearance: none;
    background-color: #fff;
    background-image:
      linear-gradient(45deg, transparent 41%, #444 42%, #444 59%, transparent 60%),
      linear-gradient(-45deg, transparent 41%, #444 42%, #444 59%, transparent 60%);
    background-position: right 18px center, right 12px center;
    background-size: 6px 6px;
    background-repeat: no-repeat;
    font: inherit;
    text-overflow: ellipsis;
    border: 1px solid #b5b5b5;
    border-radius: 5px;
  }
  .color-menu button, .navigation button {
    width: 32px;
    height: 32px;
    box-sizing: border-box;
    margin: 3px;
    border: 1px solid #b5b5b5;
    border-radius: 5px;
    cursor: pointer;
  }
  .navigation { display: flex; justify-content: center; }
  .navigation button {
    color: #222; background: #f5f5f5;
    display: flex; justify-content: center; align-items: center;
  }
  .navigation button::before { content: ""; display: block; }
  #previous-image::before, #next-image::before {
    width: 7px; height: 7px;
    border: solid currentColor;
    border-width: 0 2px 2px 0;
  }
  #previous-image::before { transform: translateX(1px) rotate(135deg); }
  #next-image::before { transform: translateX(-1px) rotate(-45deg); }
  #slide-playback::before {
    border: solid transparent;
    border-width: 6px 0 6px 9px;
    border-left-color: currentColor;
  }
  #slide-playback[data-playing="true"]::before {
    box-sizing: border-box;
    width: 10px; height: 12px;
    border: solid currentColor;
    border-width: 0 3px;
  }
  .navigation button:disabled { opacity: .4; cursor: default; }
  #favorite-work {
    position: absolute;
    left: 50%;
    bottom: calc(50% + var(--nav-icon-size) / 2 + 8px);
    transform: translateX(-50%);
    width: var(--nav-icon-size);
    height: var(--nav-icon-size);
    font-size: calc(var(--nav-icon-size) * .42);
    line-height: 1;
  }
  #favorite-work .image-navigation-icon { max-width: none; }
  #favorite-work[hidden] { display: none; }
  #favorite-work[aria-pressed="true"], .collage-favorite[aria-pressed="true"] { color: #ffe189; }
  #favorite-work[data-error="true"], .collage-favorite[data-error="true"] { color: #ff9a94; }
  .swatches {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 6px;
  }
  .color-menu .swatches button { width: 100%; margin: 0; }
  .random-options { display: flex; flex-wrap: wrap; }
  .random-choices {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    margin-left: auto;
  }
  .random-option {
    display: inline-flex;
    align-items: center;
    margin-left: 12px;
    cursor: pointer;
  }
  .random-option input { margin: 0 5px 0 0; }
  .museum-type-options {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
    gap: 4px 8px;
  }
  .museum-type-options .random-option { margin-left: 0; }
  .color-menu button[aria-pressed="true"] { border: 2px solid #444; }
  .color-menu :focus { outline: 2px solid #2672bd; outline-offset: 2px; }
  .remote-header { display: none; }
  .remote-preview { display: none; }
  .remote-actions { display: none; }
  html.remote-page, .remote-page body, .remote-page .remote-content {
    overscroll-behavior-y: none;
  }
  body.remote {
    --remote-gap: 12px;
    --remote-gutter-left: max(var(--remote-gap), env(safe-area-inset-left, 0px));
    --remote-gutter-right: max(var(--remote-gap), env(safe-area-inset-right, 0px));
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    height: 100%;
    height: 100dvh;
    overflow: hidden;
    background: #eeeeee !important;
    box-shadow: none;
    color: #242424;
    font: 16px/1.45 system-ui, sans-serif;
  }
  .remote .remote-content {
    min-height: 0;
    overflow-y: auto;
    padding: var(--remote-gap) var(--remote-gutter-right)
      calc(var(--remote-gap) + env(safe-area-inset-bottom, 0px)) var(--remote-gutter-left);
  }
  .remote .remote-header {
    display: grid;
    position: relative;
    gap: var(--remote-gap);
    width: calc(100% - var(--remote-gutter-left) - var(--remote-gutter-right));
    max-width: 520px;
    box-sizing: border-box;
    margin: 0 auto;
    padding: var(--remote-gap) 0;
    border-bottom: 1px solid #d6d6d6;
  }
  .remote-refresh-hint {
    position: absolute;
    z-index: 20;
    top: calc(100% + 6px);
    left: 50%;
    transform: translateX(-50%);
    padding: 5px 12px;
    border-radius: 6px;
    background: #394d69;
    color: #fff;
    font-size: 13px;
    white-space: nowrap;
    pointer-events: none;
  }
  .remote-heading {
    position: relative;
    display: grid;
    grid-template-columns: minmax(0, 1fr) fit-content(44%);
    align-items: center;
    gap: 8px;
  }
  .remote-header h1 { font-size: clamp(17px, 4.65vw, 24px); font-weight: 650; line-height: 1.25; margin: 0; }
  .remote-header h1 button {
    display: block;
    width: 100%;
    padding: 0;
    border: 0;
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .remote-header h1 button::after {
    content: "";
    position: absolute;
    inset: 0;
  }
  #remote-power {
    display: grid;
    place-items: center;
    background: #fff;
    color: #242424;
  }
  #remote-power::before { content: none; }
  #remote-power[data-state="on"] { background: #d7eddf; color: #175333; }
  #remote-power:disabled { opacity: .55; cursor: default; }
  #remote-power-message { grid-column: 1 / -1; color: #664500; font-size: 13px; }
  #remote-status {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    justify-self: end;
    min-height: clamp(21.25px, 5.8125vw, 30px);
    padding: 0 8px;
    border-radius: 6px;
    font-size: clamp(11px, 2.8vw, 14px);
    line-height: 1.2;
    text-align: right;
    font-weight: 550;
    background: #fff0c4;
    color: #664500;
  }
  #remote-status[data-state="connected"] { background: #d7eddf; color: #175333; }
  #remote-status[data-state="error"] { background: #f9dedc; color: #8b2926; }
  .remote .remote-preview:not([hidden]) {
    display: block;
    position: relative;
    box-sizing: content-box;
    width: calc(100% - 20px);
    max-width: 500px;
    border: 10px solid #fff;
    aspect-ratio: 16 / 9;
    container-type: size;
    --frame-unit: 1cqh;
    margin: 0 auto var(--remote-gap);
    overflow: hidden;
    border-radius: 9px;
  }
  .remote-preview .credit { font-size: calc(1.35 * var(--frame-unit)); }
  .remote-actions > .navigation-row { display: block; }
  .remote-actions > .navigation-row > span { display: none; }
  .remote .remote-actions {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    --control-gap: 6px;
    gap: 4px var(--control-gap);
  }
  .remote-actions label {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    min-height: 44px;
    justify-self: end;
    cursor: pointer;
  }
  #send-update {
    justify-self: stretch;
    min-height: 44px;
    padding: 8px 10px;
    border: 0;
    border-radius: 6px;
    background: #162d50;
    color: #fff;
    font: inherit;
  }
  #send-update:disabled { background: #405572; color: #e4e9f1; }
  #remote-update-status { display: block; color: #405a50; font-size: 13px; }
  #remote-update-status { grid-column: 1 / -1; }
  #remote-update-status:empty { display: none; }
  .remote .color-menu {
    position: static;
    width: 100%;
    max-width: 520px;
    max-height: none;
    margin: 0 auto;
    padding: 14px 18px;
    font-size: 16px;
    box-shadow: none;
    border-color: #d3dbd4;
  }
  .remote .menu-section + .menu-section { margin-top: 16px; padding-top: 14px; }
  .remote .menu-row + .menu-row { margin-top: 8px; }
  .remote .menu-row select { min-height: 42px; }
  .museum-search-form { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .museum-search-form h2 { margin: 0; }
  .museum-search-form .museum-type-options {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .museum-search-controls {
    display: grid;
    grid-template-columns: minmax(0, 1fr) fit-content(55%);
    gap: 6px;
  }
  .museum-search-presets { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .museum-search-form input[type="search"], .color-menu .museum-search-controls button {
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
    min-height: 44px;
    height: auto;
    margin: 0;
    border: 1px solid #b7b7b7;
    border-radius: 6px;
    padding: 6px 8px;
    font: inherit;
  }
  .color-menu .museum-search-controls button {
    background: #f2f2f2;
    color: #242424;
    overflow-wrap: anywhere;
  }
  .color-menu .museum-search-presets button[aria-pressed="true"] {
    background: #162d50;
    border: 1px solid #162d50;
    color: #fff;
  }
  #museum-search-status { font-size: 13px; }
  #museum-search-status:empty { display: none; }
  .remote-actions .navigation { gap: var(--control-gap); }
  .remote-actions .navigation button { width: 60px; height: 44px; margin: 0; }
  .remote .swatches button { height: 44px; }
  .remote .random-option { min-height: 36px; }
  @media (max-width: 470px) {
    .museum-search-form .menu-row { grid-template-columns: minmax(0, 1fr); }
    .remote .remote-header { padding-block: 34px 6px; }
    .remote .remote-actions {
      --control-gap: 3px;
      grid-template-columns: minmax(0, 1fr) auto max-content;
      font-size: 13px;
    }
    .remote-actions .navigation button { width: clamp(32px, 10vw, 46px); }
    #send-update { padding: 4px 6px; min-height: 44px; }
    .remote-actions label { gap: 2px; white-space: nowrap; }
  }
  html.cursor-hidden, html.cursor-hidden * { cursor: none !important; }
  [hidden] { display: none; }
</style>
<body>
<header class="remote-header">
  <div class="remote-heading">
    <h1><button id="remote-reload" type="button" title="Seite neu laden">frame.AI Local Fernbedienung</button></h1>
    <div id="remote-status" role="status">Verbindung wird geprüft …</div>
  </div>
  <div id="remote-actions" class="remote-actions">
    <button id="send-update" type="button" disabled>Update</button>
    <label><input id="live-update" type="checkbox">Live-Update</label>
    <span id="remote-update-status" role="status"></span>
    <div id="remote-power-message" role="status" hidden></div>
  </div>
  <div id="remote-refresh-hint" class="remote-refresh-hint" aria-hidden="true" hidden></div>
</header>
<div class="remote-content">
<figure id="remote-preview" class="remote-preview" hidden>
  <img id="remote-preview-image" alt="Aktuelles Bild am Frame" decoding="async">
</figure>
<main id="frame">
  <p id="status" role="status">Bild wird geladen …</p>
  <div id="credit" class="credit" hidden>
    <div id="credit-lines" class="credit-lines">
      <span id="credit-title" class="credit-title"></span>
      <span id="credit-byline"></span>
      <span id="credit-source"></span>
    </div>
  </div>
  <div id="image-navigation" class="image-navigation" role="group" aria-label="Bildsteuerung im Foto" hidden>
    <button id="image-previous" type="button" data-direction="previous" aria-label="Vorheriges Bild" title="Vorheriges Bild" disabled><span class="image-navigation-icon" aria-hidden="true"></span></button>
    <button id="image-playback" type="button" data-playing="true" aria-label="Diashow pausieren" title="Diashow pausieren"><span class="image-navigation-icon" aria-hidden="true"></span></button>
    <button id="image-next" type="button" data-direction="next" aria-label="Nächstes Bild" title="Nächstes Bild" disabled><span class="image-navigation-icon" aria-hidden="true"></span></button>
    <button id="favorite-work" type="button" aria-label="Favorit" aria-pressed="false" hidden><span class="image-navigation-icon" aria-hidden="true">☆</span></button>
  </div>
</main>
<div id="color-menu" class="color-menu" role="group" aria-label="Bilderrahmen einstellen" hidden>
  <section class="menu-section" aria-labelledby="image-source-title">
    <h2 id="image-source-title">Bildquelle</h2>
    <div class="menu-row">
      <label for="album-folder">Ordner lokal</label>
      <select id="album-folder"><option disabled selected>–</option><option value="">Hauptordner</option></select>
    </div>
    <div class="menu-row" style="display:none">
      <label for="museum-folder">Museum</label>
      <select id="museum-folder"><option disabled selected>–</option></select>
    </div>
    <div class="menu-row" style="display:none">
      <label for="artist-folder">Künstler</label>
      <select id="artist-folder"><option disabled selected>–</option></select>
    </div>
    <div class="menu-row">
      <label for="collection-folder">Sammlung</label>
      <select id="collection-folder"><option disabled selected>–</option></select>
    </div>
    <div id="museum-types" class="menu-row" role="group" aria-labelledby="museum-types-label" hidden>
      <span id="museum-types-label">Werkarten</span>
      <div class="museum-type-options">
        <label class="random-option"><input type="checkbox" value="Painting" checked>Gemälde</label>
        <label class="random-option"><input type="checkbox" value="Drawing">Zeichnungen</label>
        <label class="random-option"><input type="checkbox" value="Print">Druckgrafik</label>
        <label class="random-option"><input type="checkbox" value="Photograph">Fotografien</label>
      </div>
    </div>
    <div class="menu-row">
      <label for="slide-interval">Bildintervall</label>
      <select id="slide-interval">
        <option value="5">5 Sekunden</option>
        <option value="10">10 Sekunden</option>
        <option value="30" selected>30 Sekunden</option>
        <option value="60">1 Minute</option>
        <option value="180">3 Minuten</option>
        <option value="300">5 Minuten</option>
        <option value="600">10 Minuten</option>
        <option value="1200">20 Minuten</option>
        <option value="1800">30 Minuten</option>
        <option value="3600">1 Stunde</option>
        <option value="7200">2 Stunden</option>
        <option value="10800">3 Stunden</option>
        <option value="18000">5 Stunden</option>
        <option value="36000">10 Stunden</option>
        <option value="43200">12 Stunden</option>
        <option value="86400">1 Tag</option>
      </select>
    </div>
  </section>
  <form id="museum-search-form" class="menu-section museum-search-form" aria-labelledby="museum-search-title" hidden>
    <h2 id="museum-search-title"><label for="museum-query">Motivsuche</label></h2>
    <div class="museum-search-controls">
      <input id="museum-query" type="search" maxlength="100" placeholder="z. B. Winter landscape">
      <button type="submit">Am Frame anzeigen</button>
    </div>
    <div class="museum-search-controls museum-search-presets">
      <button type="button" aria-pressed="false" data-museum-preset data-aliases="weihnachten,christmas">Weihnachtliche Kunst</button>
      <button type="button" aria-pressed="false" data-museum-preset>Winterlandschaften</button>
    </div>
    <div class="menu-row" role="group" aria-labelledby="museum-search-types-label">
      <span id="museum-search-types-label">Werkarten</span>
      <div class="museum-type-options">
        <label class="random-option"><input type="checkbox" value="Painting" checked>Gemälde</label>
        <label class="random-option"><input type="checkbox" value="Drawing">Zeichnungen</label>
        <label class="random-option"><input type="checkbox" value="Print">Druckgrafik</label>
        <label class="random-option"><input type="checkbox" value="Photograph">Fotografien</label>
      </div>
    </div>
    <span id="museum-search-status" role="status"></span>
  </form>
  <section class="menu-section" aria-labelledby="layout-title">
    <h2 id="layout-title">Layout</h2>
    <div class="menu-row">
      <label for="frame-preset">Preset</label>
      <select id="frame-preset">
        <option value="" disabled selected>Individuell</option>
        <option value="art">Art</option>
        <option value="photo">Foto</option>
      </select>
    </div>
    <div id="navigation-row" class="menu-row navigation-row">
      <span>Bild wechseln</span>
      <div class="navigation" role="group" aria-label="Diashow-Steuerung">
        <button id="previous-image" type="button" aria-label="Vorheriges Bild" title="Vorheriges Bild" disabled></button>
        <button id="slide-playback" type="button" data-playing="true" aria-label="Diashow pausieren" title="Diashow pausieren"></button>
        <button id="next-image" type="button" aria-label="Nächstes Bild" title="Nächstes Bild" disabled></button>
        <button id="remote-power" type="button" aria-label="TV-Status wird geprüft" title="TV-Status wird geprüft" disabled hidden>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M12 3v9m-5.7-6a8 8 0 1 0 11.4 0"/>
          </svg>
        </button>
      </div>
    </div>
    <div class="menu-row">
      <label for="mat-mode">Darstellung</label>
      <select id="mat-mode">
        <option value="on">Mit Passepartout</option>
        <option value="off">Ohne Passepartout</option>
        <option value="fullscreen-fit">Vollbild einpassen</option>
        <option value="fullscreen-cover">Vollbild zuschneiden</option>
        <optgroup label="Collage">
          <option value="collage-center">Collage · Mitte</option>
          <option value="collage-mosaic">Collage · Mosaik</option>
          <option value="collage-column">Collage · Galerie</option>
          <option value="collage-offset">Collage · Versetzt</option>
          <option value="collage-panorama">Collage · Panorama</option>
        </optgroup>
      </select>
    </div>
    <div class="menu-row">
      <label for="edge-width">Kantenbreite</label>
      <select id="edge-width">
        <option value="none">Keine</option>
        <option value="thin">Schmal</option>
        <option value="medium" selected>Mittel</option>
        <option value="wide">Breit</option>
      </select>
    </div>
    <div class="menu-row">
      <label for="edge-light">Kantenlicht</label>
      <select id="edge-light">
        <option value="off">Aus</option>
        <option value="soft">Sanft</option>
        <option value="strong" selected>Deutlich</option>
      </select>
    </div>
    <div class="menu-row">
      <label for="photo-gap">Innenabstand</label>
      <select id="photo-gap">
        <option value="none">Kein</option>
        <option value="thin">Schmal</option>
        <option value="wide">Breit</option>
        <option value="extra-wide">Extra breit</option>
        <option value="extra-wide-2x">Extra breit ×2</option>
        <option value="extra-wide-4x">Extra breit ×4</option>
      </select>
    </div>
    <div class="menu-row">
      <label for="photo-size">Bildgröße</label>
      <select id="photo-size">
        <option value="large">Groß</option>
        <option value="classic">Klassisch</option>
      </select>
    </div>
    <div class="menu-row">
      <label for="mat-texture">Struktur</label>
      <select id="mat-texture">
        <option value="paper">Feines Papier</option>
        <option value="smooth">Glatt</option>
        <option value="linen">Leinen</option>
        <option value="card">Karton</option>
      </select>
    </div>
  </section>
  <section class="menu-section" aria-labelledby="mat-color-title">
    <h2 id="mat-color-title">Hintergrundfarbe</h2>
    <div class="menu-row">
      <span>Standardfarben</span>
      <div id="standard-colors" class="swatches">
        <button type="button" data-color="#fafafa" style="background:#fafafa" aria-label="Weiß" aria-pressed="true" title="Weiß"></button>
        <button type="button" data-color="#e5dfd4" style="background:#e5dfd4" aria-label="Natur" aria-pressed="false" title="Natur"></button>
        <button type="button" data-color="#c5c6c8" style="background:#c5c6c8" aria-label="Grau" aria-pressed="false" title="Grau"></button>
        <button type="button" data-color="#28292c" style="background:#28292c" aria-label="Anthrazit" aria-pressed="false" title="Anthrazit"></button>
        <button type="button" data-color="#000000" style="background:#000000" aria-label="Schwarz" aria-pressed="false" title="Schwarz"></button>
      </div>
    </div>
    <div class="menu-row">
      <span>Bildfarben</span>
      <div id="image-colors" class="swatches" hidden></div>
    </div>
    <div class="menu-row">
      <label for="image-color-mode">Bildfarbtöne</label>
      <select id="image-color-mode">
        <option value="normal">Normal</option>
        <option value="pastel" selected>Pastell</option>
      </select>
    </div>
    <div class="menu-row">
      <label for="pastell-helligkeit">Pastellhelligkeit</label>
      <select id="pastell-helligkeit">
        <option value="intense">Kräftig</option>
        <option value="rich">Satter</option>
        <option value="muted">Gedämpft</option>
        <option value="standard" selected>Standard</option>
        <option value="light">Sehr hell</option>
      </select>
    </div>
    <div class="menu-row random-options" role="group" aria-labelledby="background-random-label">
      <span id="background-random-label">Zufall</span>
      <div class="random-choices">
        <label class="random-option"><input id="random-standard" type="checkbox">Standardfarben</label>
        <label class="random-option"><input id="random-image" type="checkbox">Bildfarben</label>
      </div>
    </div>
  </section>
  <section class="menu-section" aria-labelledby="gap-color-title">
    <h2 id="gap-color-title">Passepartoutfarbe</h2>
    <div class="menu-row">
      <span id="gap-white-label">Weißtöne</span>
      <div id="gap-white-colors" class="swatches" role="group" aria-labelledby="gap-white-label">
        <button type="button" data-gap-color="#fcfaf6" style="background:#fcfaf6" aria-label="Papierweiß" title="Papierweiß"></button>
        <button type="button" data-gap-color="#f6f5f2" style="background:#f6f5f2" aria-label="Gebrochenes Weiß" title="Gebrochenes Weiß"></button>
        <button type="button" data-gap-color="#f1eee5" style="background:#f1eee5" aria-label="Wollweiß" title="Wollweiß"></button>
        <button type="button" data-gap-color="#eae4d7" style="background:#eae4d7" aria-label="Elfenbein" title="Elfenbein"></button>
        <button type="button" data-gap-color="#e3e3df" style="background:#e3e3df" aria-label="Nebelweiß" title="Nebelweiß"></button>
      </div>
    </div>

    <div class="menu-row">
      <span id="gap-image-label">Bildfarben</span>
      <div id="gap-image-colors" class="swatches" role="group" aria-labelledby="gap-image-label" hidden></div>
    </div>
    <div class="menu-row">
      <label for="gap-image-mode">Bildfarbtöne</label>
      <select id="gap-image-mode">
        <option value="normal">Normal</option>
        <option value="pastel" selected>Pastell</option>
      </select>
    </div>
    <div class="menu-row">
      <label for="innenabstand-pastell-helligkeit">Pastellhelligkeit</label>
      <select id="innenabstand-pastell-helligkeit">
        <option value="intense">Kräftig</option>
        <option value="rich">Satter</option>
        <option value="muted">Gedämpft</option>
        <option value="standard" selected>Standard</option>
        <option value="light">Sehr hell</option>
      </select>
    </div>
    <div class="menu-row random-options" role="group" aria-labelledby="mat-random-label">
      <span id="mat-random-label">Zufall</span>
      <div class="random-choices">
        <label class="random-option"><input id="gap-random-white" type="checkbox">Weißtöne</label>
        <label class="random-option"><input id="gap-random-image" type="checkbox">Bildfarben</label>
      </div>
    </div>
  </section>
</div>
</div>
<script>
  (function () {
    var remote = document.body.classList.contains('remote');
    var frame = document.getElementById('frame');
    var preview = document.getElementById('remote-preview');
    var status = document.getElementById('status');
    var credit = document.getElementById('credit');
    var creditLines = document.getElementById('credit-lines');
    var creditTitle = document.getElementById('credit-title');
    var creditByline = document.getElementById('credit-byline');
    var creditSource = document.getElementById('credit-source');
    var creditedArtwork = '';
    var menu = document.getElementById('color-menu');
    var sourceFields = ['album-folder', 'museum-folder', 'artist-folder', 'collection-folder'].map(function (id) {
      return document.getElementById(id);
    });
    var museumTypeRow = document.getElementById('museum-types');
    var museumTypeBoxes = Array.prototype.slice.call(museumTypeRow.querySelectorAll('input'));
    var museumSearchTypeBoxes = Array.prototype.slice.call(document.querySelectorAll('#museum-search-form input[type="checkbox"]'));
    var museumPresetButtons = [];
    var museumFolder = 'Cleveland Museum (Test)';
    var metFolder = 'The Met Museum';
    var museums = {cleveland: 'Cleveland Museum of Art', met: 'The Metropolitan Museum of Art',
      chicago: 'Art Institute of Chicago', rijks: 'Rijksmuseum'};
    var museumFolders = [];
    var museumSearchFolder = '@museum-search';
    var favoritesFolder = '@favorites';
    var favoriteButton = document.getElementById('favorite-work');
    var favoritesVersion;
    var slideInterval = document.getElementById('slide-interval');
    var previousButton = document.getElementById('previous-image');
    var playbackButton = document.getElementById('slide-playback');
    var nextButton = document.getElementById('next-image');
    var imageNavigation = document.getElementById('image-navigation');
    var imagePrevious = document.getElementById('image-previous');
    var imagePlayback = document.getElementById('image-playback');
    var imageNext = document.getElementById('image-next');
    var matSelect = document.getElementById('mat-mode');
    var textureSelect = document.getElementById('mat-texture');
    var standardColors = document.getElementById('standard-colors');
    var imageColorMode = document.getElementById('image-color-mode');
    var imageColors = document.getElementById('image-colors');
    var frequentImageColors = [];
    var backgroundImageColors = [];
    var gapWhiteColors = document.getElementById('gap-white-colors');
    var gapImageMode = document.getElementById('gap-image-mode');
    var gapImageColors = document.getElementById('gap-image-colors');
    var gapRandomWhite = document.getElementById('gap-random-white');
    var gapRandomImage = document.getElementById('gap-random-image');
    var defaultGapColor = '#f6f5f2';
    var gapColorChoice = readSetting('innenabstand-farbe') || defaultGapColor;
    var diverseImageColors = [];
    var activeGapImageColors = [];
    var randomGapColor;
    var currentGapColor = defaultGapColor;
    var randomStandard = document.getElementById('random-standard');
    var randomImage = document.getElementById('random-image');
    var currentColor = '#fafafa';
    var displayedImage;
    var displayedCollage;
    var collageHistory = [];
    var collageFetch;
    var collageCounts = {
      'collage-center': 5, 'collage-mosaic': 5, 'collage-column': 4,
      'collage-offset': 5, 'collage-panorama': 5
    };
    var fadingImage;
    var fadeTimer;
    var slideTimer;
    var loadingImage = false;
    var pendingAutomatic = false;
    var paused = false;
    var imageLoadNumber = 0;
    var imageUrls = [];
    var upcoming = [];
    var history = [];
    var historyPosition = -1;
    var selectedFolder = readSetting('ordner') || '';
    var museumTypes = readSetting('museum-arten') || 'Painting';
    var museumQuery = readSetting('museum-motiv') || '';
    var museumSearchTypes = readSetting('museum-sucharten') || 'Painting';
    var museumPage = 0;
    var museumNextPage = null;
    var loadedMuseumPage;
    var museumPreviousUrl;
    var folderList;
    var requestNumber = 0;
    var menuTimer;
    var cursorTimer;
    var samsungDisplay = !remote && /Tizen|Smart-TV|SamsungBrowser/i.test(navigator.userAgent);
    var pointerResumeDelay = samsungDisplay ? 2500 : 500;
    var lastPointerCheck = Date.now();
    var pointerReadyAt = lastPointerCheck + pointerResumeDelay;
    var lastPointerX;
    var lastPointerY;
    var keyboardMode = false;
    var applyingControls = false;
    var controlChanges = {};
    var controlOutbox = [];
    var controlSending = false;
    var controlSendTimer;
    var liveUpdate = document.getElementById('live-update');
    var sendUpdate = document.getElementById('send-update');
    var sendStatus = document.getElementById('remote-update-status');
    var controlPolling = false;
    var commandEpoch;
    var commandSequence;
    var lastReportAt = 0;
    var displayReporting = false;
    var reportedImage;
    var previewFetch;
    var shownPreviewKey;
    var previewArtwork;
    var previewMuseumSource;
    var previewLocation;
    var previewObjectUrl;
    var displayId = controlId();
    var reportedPalettes;
    var reportedGapColor;
    var remoteSettingsLoaded = false;
    var loadedFolder;

    function readSetting(key) {
      if (remote) return null;
      try { return window.localStorage.getItem('bilderrahmen-' + key); } catch (error) { return null; }
    }

    function writeSetting(key, value) {
      cacheSetting(key, value);
      if (applyingControls) return;
      controlChanges[key] = value;
      if (remote) {
        sendUpdate.disabled = false;
        sendStatus.textContent = 'Ungesendete Änderungen';
        if (!liveUpdate.checked) return;
      }
      clearTimeout(controlSendTimer);
      controlSendTimer = setTimeout(flushControlChanges, 80);
    }

    function cacheSetting(key, value) {
      if (remote) return;
      try { window.localStorage.setItem('bilderrahmen-' + key, value); } catch (error) {}
    }

    function bindPresentationSetting(id, key, attribute) {
      var select = document.getElementById(id);
      var defaultValue = select.value;
      select.value = readSetting(key) || defaultValue;
      if (!select.value) select.value = defaultValue;
      document.body.setAttribute(attribute, select.value);
      select.addEventListener('change', function () {
        document.body.setAttribute(attribute, select.value);
        writeSetting(key, select.value);
        fitImage();
        if (!keyboardMode) select.blur();
        showMenu();
      });
    }

    bindPresentationSetting('edge-width', 'kantenbreite', 'data-edge');
    bindPresentationSetting('edge-light', 'kantenlicht', 'data-edge-light');
    bindPresentationSetting('photo-gap', 'innenabstand', 'data-photo-gap');
    bindPresentationSetting('photo-size', 'bildgroesse', 'data-photo-size');

    function setMatColor(color) {
      if (!/^#[0-9a-f]{6}$/i.test(color)) return;
      color = color.toLowerCase();
      currentColor = color;
      (remote ? preview : document.body).style.backgroundColor = color;
      var red = parseInt(color.slice(1, 3), 16);
      var green = parseInt(color.slice(3, 5), 16);
      var blue = parseInt(color.slice(5, 7), 16);
      var brightness = .2126 * red + .7152 * green + .0722 * blue;
      document.body.classList.toggle('dark-mat', brightness < 135);
      var swatches = menu.querySelectorAll('button[data-color]');
      for (var index = 0; index < swatches.length; index += 1) {
        var matches = swatches[index].getAttribute('data-color') === color;
        swatches[index].setAttribute('aria-pressed', matches ? 'true' : 'false');
      }
    }

    function updateGapColor() {
      var choice = /^(?:image|pastel)-([0-5])$/.exec(gapColorChoice);
      var imageIndex = choice ? Math.min(Number(choice[1]), activeGapImageColors.length - 1) : -1;
      var manualGapColor = choice ? activeGapImageColors[imageIndex] || defaultGapColor : gapColorChoice;
      var displayColor = remote ? reportedGapColor : randomGapColor;
      currentGapColor = displayColor || (/^#[0-9a-f]{6}$/i.test(manualGapColor) ? manualGapColor : defaultGapColor);
      var gapVisible = document.body.getAttribute('data-photo-gap') !== 'none' && matSelect.value === 'on';
      if (displayedImage) displayedImage.style.backgroundColor = gapVisible ? currentGapColor : '';
      if (fadingImage) fadingImage.style.backgroundColor = gapVisible ? currentGapColor : '';
      var buttons = gapWhiteColors.querySelectorAll('button');
      for (var index = 0; index < buttons.length; index += 1) {
        buttons[index].setAttribute('aria-pressed', String((displayColor || gapColorChoice) === buttons[index].getAttribute('data-gap-color')));
      }
      for (var index = 0; index < gapImageColors.children.length; index += 1) {
        var selected = displayColor ? activeGapImageColors[index] === displayColor : index === imageIndex;
        gapImageColors.children[index].setAttribute('aria-pressed', String(selected));
      }
    }

    function showMenu() {
      if (remote || applyingControls) return;
      menu.hidden = false;
      clearTimeout(menuTimer);
      menuTimer = setTimeout(function () {
        var focused = document.activeElement;
        if (focused && menu.contains(focused) && (keyboardMode || focused.tagName === 'SELECT')) return;
        menu.hidden = true;
      }, 4500);
    }

    function showMenuFromPointer() {
      if (remote) return;
      keyboardMode = false;
      document.documentElement.classList.remove('keyboard-controls');
      document.documentElement.classList.remove('cursor-hidden');
      clearTimeout(cursorTimer);
      cursorTimer = setTimeout(hideCursor, 3000);
      showMenu();
    }

    function hideCursor() {
      if (remote) return;
      clearTimeout(cursorTimer);
      document.documentElement.classList.remove('keyboard-controls');
      document.documentElement.classList.add('cursor-hidden');
    }

    function resetPointerOnResume() {
      if (remote) return;
      lastPointerCheck = Date.now();
      pointerReadyAt = lastPointerCheck + pointerResumeDelay;
      lastPointerX = lastPointerY = undefined;
      hideCursor();
    }

    function checkPointerResume() {
      if (!samsungDisplay) return;
      var now = Date.now();
      // Some TV browsers resume a suspended page without a visibility event.
      if (now - lastPointerCheck > 5000) resetPointerOnResume();
      lastPointerCheck = now;
    }

    function handleMouseMove(event) {
      checkPointerResume();
      if (event.clientX === lastPointerX && event.clientY === lastPointerY) return;
      var firstPosition = lastPointerX === undefined;
      lastPointerX = event.clientX;
      lastPointerY = event.clientY;
      if (!remote && (Date.now() < pointerReadyAt || (samsungDisplay && firstPosition))) return;
      showMenuFromPointer();
      var target = event.target;
      if (imageNavigation.hidden || menu.contains(target) || (remote && !preview.contains(target))) return;
      if (favoriteButton.contains(target) || target.closest('.collage-favorite')) return;
      if (document.activeElement !== imagePlayback) imagePlayback.focus({preventScroll: true});
    }

    var manualImageColor = readSetting('hintergrund-quelle') === 'bild';
    var savedColor = readSetting('hintergrund');
    if (savedColor && (/^#(fafafa|e5dfd4|c5c6c8|28292c|000000)$/i.test(savedColor)
        || manualImageColor)) setMatColor(savedColor);
    var manualColor = currentColor;
    imageColorMode.value = readSetting('bildfarbton') === 'normal' ? 'normal' : 'pastel';
    var backgroundPastel = document.getElementById('pastell-helligkeit');
    backgroundPastel.value = readSetting('pastell-helligkeit') || 'standard';
    if (!backgroundPastel.value) backgroundPastel.value = 'standard';
    backgroundPastel.disabled = imageColorMode.value !== 'pastel';
    imageColorMode.addEventListener('change', changebackgroundPastel);
    backgroundPastel.addEventListener('change', changebackgroundPastel);
    function changebackgroundPastel(event) {
      var selectedIndex = manualImageColor ? backgroundImageColors.indexOf(manualColor) : -1;
      writeSetting(event.target === imageColorMode ? 'bildfarbton' : 'pastell-helligkeit', event.target.value);
      backgroundPastel.disabled = imageColorMode.value !== 'pastel';
      renderBackgroundImageColors();
      if (randomImage.checked) applyRandomColor();
      else if (!applyingControls && !randomStandard.checked && selectedIndex >= 0) {
        saveManualMatColor(backgroundImageColors[selectedIndex], true);
      }
      if (!keyboardMode) event.target.blur();
      showMenu();
    }
    randomStandard.checked = readSetting('zufall-standard') === 'on';
    randomImage.checked = readSetting('zufall-bild') === 'on';
    randomStandard.addEventListener('change', updateRandomSettings);
    randomImage.addEventListener('change', updateRandomSettings);
    gapImageMode.value = readSetting('innenabstand-bildfarbton') === 'normal' ? 'normal' : 'pastel';
    gapRandomWhite.checked = readSetting('innenabstand-zufall-weiss') === 'on';
    gapRandomImage.checked = readSetting('innenabstand-zufall-bild') === 'on';
    gapRandomWhite.addEventListener('change', updateGapRandomSettings);
    gapRandomImage.addEventListener('change', updateGapRandomSettings);
    var gapPastel = document.getElementById('innenabstand-pastell-helligkeit');
    gapPastel.value = readSetting('innenabstand-pastell-helligkeit') || 'standard';
    if (!gapPastel.value) gapPastel.value = 'standard';
    gapPastel.disabled = gapImageMode.value !== 'pastel';
    gapImageMode.addEventListener('change', changegapPastel);
    gapPastel.addEventListener('change', changegapPastel);
    function changegapPastel(event) {
      writeSetting(event.target === gapImageMode ? 'innenabstand-bildfarbton' : 'innenabstand-pastell-helligkeit', event.target.value);
      gapPastel.disabled = gapImageMode.value !== 'pastel';
      renderGapImageColors();
      if (gapRandomImage.checked) applyRandomGapColor();
      else updateGapColor();
      if (!keyboardMode) event.target.blur();
      showMenu();
    }
    var savedTexture = readSetting('struktur');
    matSelect.value = readSetting('passepartout') || (savedTexture === 'none' ? 'off' : 'on');
    if (!matSelect.value) matSelect.value = 'on';
    document.body.setAttribute('data-mat', matSelect.value);
    matSelect.addEventListener('change', function () {
      var wasCollage = collageCounts[document.body.getAttribute('data-mat')];
      document.body.setAttribute('data-mat', matSelect.value);
      writeSetting('passepartout', matSelect.value);
      if (!remote && (wasCollage || collageCounts[matSelect.value]) && historyPosition >= 0) {
        showSlide(history[historyPosition]);
      }
      fitImage();
      if (!keyboardMode) matSelect.blur();
      showMenu();
    });
    textureSelect.value = savedTexture || 'paper';
    if (!textureSelect.value) textureSelect.value = 'paper';
    document.body.setAttribute('data-texture', textureSelect.value);
    textureSelect.addEventListener('change', function () {
      document.body.setAttribute('data-texture', textureSelect.value);
      writeSetting('struktur', textureSelect.value);
      fitImage();
      if (!keyboardMode) textureSelect.blur();
      showMenu();
    });
    function updateMuseumTypes() {
      var selected = museumTypes.split(',');
      museumTypeRow.hidden = !isMuseumFolder();
      museumTypeBoxes.forEach(function (box) {
        box.checked = selected.indexOf(box.value) !== -1;
        box.disabled = box.checked && selected.length === 1;
      });
    }

    function isMuseumFolder() {
      return museumFolders.indexOf(selectedFolder) !== -1;
    }

    function resetMuseumPage() {
      museumPage = 0;
      loadedMuseumPage = undefined;
      museumNextPage = null;
      museumPreviousUrl = null;
    }

    function setMuseumTypes(value) {
      if (value === museumTypes) return false;
      museumTypes = value;
      resetMuseumPage();
      updateMuseumTypes();
      return true;
    }

    museumTypeRow.addEventListener('change', function () {
      var types = museumTypeBoxes.filter(function (box) { return box.checked; })
        .map(function (box) { return box.value; }).join(',');
      if (setMuseumTypes(types)) {
        writeSetting('museum-arten', museumTypes);
        if (!remote) {
          clearTimeout(slideTimer);
          refresh();
        }
      }
      showMenu();
    });
    updateMuseumTypes();

    sourceFields.forEach(function (field) {
      field.addEventListener('change', function () {
        if (field.selectedIndex < 1) return;
        var choice = field.value;
        document.getElementById('museum-search-status').textContent = '';
        if (choice.indexOf('@preset:') === 0) {
          museumQuery = choice.slice(8);
          museumSearchTypes = 'Painting';
          document.getElementById('museum-query').value = museumQuery;
          updateMuseumSearchTypes(museumSearchTypes);
          writeSetting('museum-motiv', museumQuery);
          writeSetting('museum-sucharten', museumSearchTypes);
          choice = museumSearchFolder;
        }
        selectedFolder = choice;
        syncSources(selectedFolder);
        resetMuseumPage();
        updateMuseumTypes();
        writeSetting('ordner', selectedFolder);
        clearTimeout(slideTimer);
        if (!keyboardMode) field.blur();
        showMenu();
        refresh();
      });
    });
    var legacyIntervals = {'0': '30', '15': '10', '20': '30', '45': '60', '120': '180'};
    var savedInterval = readSetting('bildintervall');
    var savedPlayback = readSetting('wiedergabe');
    paused = savedPlayback ? savedPlayback === 'pause' : savedInterval === '0';
    slideInterval.value = legacyIntervals[savedInterval] || savedInterval || '30';
    if (!slideInterval.value) slideInterval.value = '30';
    updatePlaybackButton();
    playbackButton.addEventListener('click', function () {
      setPaused(!paused);
      showMenu();
    });

    function setPaused(nextPaused, immediate) {
      paused = nextPaused;
      var value = nextPaused ? 'pause' : 'play';
      if (remote && immediate) {
        delete controlChanges.wiedergabe;
        sendUpdate.disabled = !Object.keys(controlChanges).length;
        enqueueControl({settings: {wiedergabe: value}});
      } else {
        writeSetting('wiedergabe', value);
      }
      if (paused && pendingAutomatic) {
        imageLoadNumber += 1;
        loadingImage = false;
        pendingAutomatic = false;
        historyPosition -= 1;
      }
      updatePlaybackButton();
      scheduleNextSlide();
    }
    slideInterval.addEventListener('change', function () {
      writeSetting('bildintervall', slideInterval.value);
      scheduleNextSlide();
      if (!keyboardMode) slideInterval.blur();
      showMenu();
    });
    previousButton.addEventListener('click', function () {
      if (remote) sendControlCommand('previous');
      else moveSlide(-1);
      showMenu();
    });
    nextButton.addEventListener('click', function () {
      if (remote) sendControlCommand('next');
      else moveSlide(1);
      showMenu();
    });
    imagePrevious.addEventListener('click', function () { previousButton.click(); });
    imageNext.addEventListener('click', function () { nextButton.click(); });
    imagePlayback.addEventListener('click', function () { setPaused(!paused, true); });
    window.addEventListener('pageshow', resetPointerOnResume);
    window.addEventListener('focus', resetPointerOnResume);
    document.addEventListener('visibilitychange', resetPointerOnResume);
    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('touchstart', function () {
      checkPointerResume();
      if (samsungDisplay) {
        if (Date.now() >= pointerReadyAt) showMenu();
      } else {
        showMenuFromPointer();
      }
    });
    document.addEventListener('keydown', function (event) {
      if (remote) return;
      if (event.key === 'Escape' || event.keyCode === 27) {
        menu.hidden = true;
        clearTimeout(menuTimer);
        hideCursor();
        return;
      }
      if (event.key === 'Tab' || event.keyCode === 9 || menu.contains(document.activeElement)) {
        keyboardMode = true;
        hideCursor();
        document.documentElement.classList.add('keyboard-controls');
        showMenu();
      }
    });
    menu.addEventListener('focusout', function () {
      if (!menu.hidden) showMenu();
    });
    updateGapColor();
    menu.addEventListener('click', function (event) {
      var gapChoice = event.target.getAttribute('data-gap-color');
      if (gapChoice) {
        gapRandomWhite.checked = false;
        gapRandomImage.checked = false;
        gapColorChoice = gapChoice;
        reportedGapColor = null;
        writeSetting('innenabstand-farbe', gapChoice);
        updateGapRandomSettings();
        return;
      }
      var color = event.target.getAttribute('data-color');
      if (!color) return;
      randomStandard.checked = false;
      randomImage.checked = false;
      saveRandomSettings();
      saveManualMatColor(color, imageColors.contains(event.target));
      showMenu();
    });

    function saveManualMatColor(color, fromImage) {
      manualColor = color;
      manualImageColor = fromImage;
      setMatColor(color);
      writeSetting('hintergrund', color);
      writeSetting('hintergrund-quelle', fromImage ? 'bild' : 'palette');
    }

    function saveRandomSettings() {
      writeSetting('zufall-standard', randomStandard.checked ? 'on' : 'off');
      writeSetting('zufall-bild', randomImage.checked ? 'on' : 'off');
    }

    function updateRandomSettings() {
      saveRandomSettings();
      if (randomStandard.checked || randomImage.checked) applyRandomColor();
      else setMatColor(manualColor);
      showMenu();
    }

    function applyRandomColor() {
      if (remote) return;
      var pool = randomStandard.checked ? readSwatchColors(standardColors, 'data-color') : [];
      if (randomImage.checked) pool = pool.concat(backgroundImageColors);
      var color = pickRandomColor(pool, currentColor);
      if (color) setMatColor(color);
    }

    function updateGapRandomSettings() {
      reportedGapColor = null;
      writeSetting('innenabstand-zufall-weiss', gapRandomWhite.checked ? 'on' : 'off');
      writeSetting('innenabstand-zufall-bild', gapRandomImage.checked ? 'on' : 'off');
      applyRandomGapColor();
      showMenu();
    }

    function applyRandomGapColor() {
      if (remote) {
        updateGapColor();
        return;
      }
      var pool = gapRandomWhite.checked ? readSwatchColors(gapWhiteColors, 'data-gap-color') : [];
      if (gapRandomImage.checked) pool = pool.concat(activeGapImageColors);
      randomGapColor = pickRandomColor(pool, currentGapColor);
      updateGapColor();
    }

    function readSwatchColors(container, attribute) {
      return Array.prototype.map.call(container.querySelectorAll('button[' + attribute + ']'), function (button) {
        return button.getAttribute(attribute);
      });
    }

    function pickRandomColor(pool, previousColor) {
      pool = pool.filter(function (color, index) { return pool.indexOf(color) === index; });
      if (pool.length > 1) pool = pool.filter(function (color) { return color !== previousColor; });
      return pool.length ? pool[Math.floor(Math.random() * pool.length)] : null;
    }

    function hueFamily(rgb, high, chroma) {
      if (chroma < 20 || high < 35) return 'neutral';

      var red = rgb[0];
      var green = rgb[1];
      var blue = rgb[2];
      var hue;
      if (high === red) hue = (green - blue) / chroma;
      else if (high === green) hue = 2 + (blue - red) / chroma;
      else hue = 4 + (red - green) / chroma;
      hue = (hue * 60 + 360) % 360;

      if (hue < 15 || hue >= 345) return 'red';
      if (hue < 43) return 'orange';
      if (hue < 58) return 'yellow';
      if (hue < 155) return 'green';
      if (hue < 195) return 'cyan';
      if (hue < 255) return 'blue';
      if (hue < 290) return 'violet';
      return 'magenta';
    }

    function dominantColors(image) {
      var paletteSize = 5;
      var canvas = document.createElement('canvas');
      canvas.width = canvas.height = 48;
      var context = canvas.getContext('2d');
      if (!context) return { frequent: [], diverse: [] };
      var pixels;
      try {
        context.drawImage(image, 0, 0, 48, 48);
        pixels = context.getImageData(0, 0, 48, 48).data;
      } catch (error) {
        return { frequent: [], diverse: [] };
      }

      // Group similar pixels, then reserve space for distinct hues before adding lighter or darker variants.
      var bins = {};
      for (var index = 0; index < pixels.length; index += 4) {
        if (pixels[index + 3] < 128) continue;
        var red = pixels[index];
        var green = pixels[index + 1];
        var blue = pixels[index + 2];
        var key = (red >> 5) * 64 + (green >> 5) * 8 + (blue >> 5);
        var bin = bins[key] || (bins[key] = { sum: [0, 0, 0], count: 0 });
        bin.sum[0] += red;
        bin.sum[1] += green;
        bin.sum[2] += blue;
        bin.count += 1;
      }
      var families = {};
      var ranked = Object.keys(bins).map(function (key) {
        var bin = bins[key];
        var rgb = bin.sum.map(function (value) { return Math.round(value / bin.count); });
        var high = Math.max(rgb[0], rgb[1], rgb[2]);
        var chroma = high - Math.min(rgb[0], rgb[1], rgb[2]);
        var name = hueFamily(rgb, high, chroma);
        var weight = bin.count * (name === 'neutral' ? 1 : 1 + chroma / 40);
        var representativeWeight = name === 'neutral' ? weight
          : bin.count * Math.pow(1 + chroma / 28, 2) * Math.min(1, high / 120);
        var family = families[name] || (families[name] = { count: 0, weight: 0, bestWeight: 0 });
        family.count += bin.count;
        family.weight += weight;
        if (representativeWeight > family.bestWeight) {
          family.bestWeight = representativeWeight;
          family.rgb = rgb;
        }
        return { rgb: rgb, weight: weight, count: bin.count };
      });
      var frequent = ranked.slice().sort(function (a, b) { return b.count - a.count; })
        .slice(0, paletteSize).map(function (entry) { return rgbToHex(entry.rgb); });
      var leadingFamilies = Object.keys(families).map(function (name) { return families[name]; })
        .filter(function (family) { return family.count >= 24; });
      leadingFamilies.sort(function (a, b) { return b.weight - a.weight; });
      ranked.sort(function (a, b) { return b.weight - a.weight; });
      var selected = [];
      leadingFamilies.concat(ranked).some(function (candidate) {
        var rgb = candidate.rgb;
        var isSimilar = selected.some(function (other) {
          var red = rgb[0] - other[0];
          var green = rgb[1] - other[1];
          var blue = rgb[2] - other[2];
          return red * red + green * green + blue * blue < 46 * 46;
        });
        if (!isSimilar) selected.push(rgb);
        return selected.length === paletteSize;
      });
      // Fill unused slots with closer tones if the photo has a narrow palette.
      ranked.some(function (candidate) {
        if (selected.length === paletteSize) return true;
        var rgb = candidate.rgb;
        var exists = selected.some(function (other) {
          return rgb[0] === other[0] && rgb[1] === other[1] && rgb[2] === other[2];
        });
        if (!exists) selected.push(rgb);
        return selected.length === paletteSize;
      });
      return { frequent: frequent, diverse: selected.map(rgbToHex) };
    }

    function rgbToHex(rgb) {
      return '#' + rgb.map(function (value) {
        return ('0' + value.toString(16)).slice(-2);
      }).join('');
    }

    var pastelLevels = {
      intense: {weight: .76, matMinimum: 145},
      rich: {weight: .62, matMinimum: 172},
      muted: {weight: .47, matMinimum: 200},
      standard: {weight: .32, matMinimum: 218},
      light: {weight: .20, matMinimum: 233}
    };

    function toPastel(color, level, useMatMinimum) {
      var profile = pastelLevels[level];
      var channels = color.slice(1).match(/../g).map(function (channel) {
        return Math.round(255 + (parseInt(channel, 16) - 255) * profile.weight);
      });
      var minimumBrightness = useMatMinimum ? profile.matMinimum : 0;
      var lift = Math.max(0, minimumBrightness - Math.max(channels[0], channels[1], channels[2]));
      return rgbToHex(channels.map(function (channel) { return channel + lift; }));
    }

    function addColorButton(container, color, label, attribute, value, pressed) {
      var swatch = document.createElement('button');
      swatch.type = 'button';
      swatch.style.backgroundColor = color;
      swatch.title = label;
      swatch.setAttribute('aria-label', label);
      swatch.setAttribute('aria-pressed', pressed ? 'true' : 'false');
      swatch.setAttribute(attribute, value);
      container.appendChild(swatch);
    }

    function renderBackgroundImageColors() {
      backgroundImageColors = imageColorMode.value === 'pastel' ? frequentImageColors.map(function (color) {
        return toPastel(color, backgroundPastel.value, false);
      }) : frequentImageColors;
      imageColors.textContent = '';
      backgroundImageColors.forEach(function (color, index) {
        addColorButton(imageColors, color, 'Bildfarbe ' + (index + 1) + ' (' + color + ')',
          'data-color', color, color === currentColor);
      });
      imageColors.hidden = backgroundImageColors.length === 0;
    }

    function renderGapImageColors() {
      activeGapImageColors = diverseImageColors;
      if (gapImageMode.value === 'pastel') {
        activeGapImageColors = [];
        diverseImageColors.forEach(function (color) {
          var pastel = toPastel(color, gapPastel.value, true);
          if (activeGapImageColors.indexOf(pastel) >= 0) pastel = toPastel(color, gapPastel.value, false);
          activeGapImageColors.push(pastel);
        });
      }
      gapImageColors.textContent = '';
      activeGapImageColors.forEach(function (color, index) {
        addColorButton(gapImageColors, color, 'Passepartout-Bildfarbe ' + (index + 1) + ' (' + color + ')',
          'data-gap-color', 'image-' + index, false);
      });
      gapImageColors.hidden = activeGapImageColors.length === 0;
    }

    function updateImageColors(image) {
      var colors = image ? dominantColors(image) : { frequent: [], diverse: [] };
      frequentImageColors = colors.frequent;
      diverseImageColors = colors.diverse;
      renderBackgroundImageColors();
      renderGapImageColors();
      applyRandomGapColor();
    }

    function fitImage() {
      updateGapColor();
      if (displayedCollage) {
        imageNavigation.style.width = '100%';
        imageNavigation.style.height = '100%';
        return;
      }
      if (!displayedImage || !displayedImage.naturalWidth) return;
      var borderWidth = displayedImage.offsetWidth - displayedImage.clientWidth;
      var borderHeight = displayedImage.offsetHeight - displayedImage.clientHeight;
      var style = window.getComputedStyle(displayedImage);
      var extraWidth = borderWidth + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
      var extraHeight = borderHeight + parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
      if (matSelect.value === 'fullscreen-cover') {
        if (!remote) {
          imageNavigation.style.width = '100%';
          imageNavigation.style.height = '100%';
        }
        alignCredit(frame.clientWidth);
        return;
      }
      var scale = Math.min(
        (frame.clientWidth - extraWidth) / displayedImage.naturalWidth,
        (frame.clientHeight - extraHeight) / displayedImage.naturalHeight
      );
      displayedImage.style.width = Math.max(0, Math.floor(displayedImage.naturalWidth * scale)) + 'px';
      displayedImage.style.height = Math.max(0, Math.floor(displayedImage.naturalHeight * scale)) + 'px';
      if (!remote) {
        imageNavigation.style.width = displayedImage.style.width;
        imageNavigation.style.height = displayedImage.style.height;
      }
      if (credit.hidden) return;
      if (matSelect.value === 'fullscreen-fit') {
        alignCredit(parseFloat(displayedImage.style.width));
        return;
      }
      alignCredit(displayedImage.offsetWidth);
      var imageBottom = (frame.clientHeight + displayedImage.offsetHeight) / 2;
      var bottom = frame.offsetParent.clientHeight - frame.offsetTop;
      var spaceForCredit = credit.offsetHeight + parseFloat(window.getComputedStyle(credit).marginTop) + (remote ? 2 : 8);
      var creditPosition = Math.min(imageBottom, bottom - spaceForCredit);
      credit.classList.toggle('over-image', creditPosition < imageBottom);
      credit.style.top = creditPosition + 'px';
    }

    function alignCredit(imageWidth) {
      var left = (frame.clientWidth - imageWidth) / 2;
      var inset = remote ? 2 : 8;
      left = Math.max(left, inset);
      credit.style.left = left + 'px';
      var availableWidth = frame.offsetParent.clientWidth - frame.offsetLeft - left - inset;
      credit.style.maxWidth = Math.max(0, Math.min(imageWidth, availableWidth)) + 'px';
      credit.style.fontSize = '';
      var fontSize = parseFloat(window.getComputedStyle(credit).fontSize);
      for (var scale = .95; scale >= .7 && creditLines.scrollHeight > creditLines.clientHeight + 1; scale -= .05) {
        credit.style.fontSize = (fontSize * scale) + 'px';
      }
    }

    function updatePlaybackButton() {
      var label = paused ? 'Diashow starten' : 'Diashow pausieren';
      [playbackButton, imagePlayback].forEach(function (button) {
        button.setAttribute('data-playing', paused ? 'false' : 'true');
        button.setAttribute('aria-label', label);
        button.title = label;
      });
    }

    function updateNavigationButtons(canNavigate) {
      previousButton.disabled = nextButton.disabled = imagePrevious.disabled = imageNext.disabled = !canNavigate;
    }

    function scheduleNextSlide() {
      clearTimeout(slideTimer);
      if (remote) return;
      var seconds = Number(slideInterval.value);
      if (!paused && imageUrls.length > 1 && !loadingImage) {
        slideTimer = setTimeout(function () { moveSlide(1, true); }, seconds * 1000);
      }
    }

    function drawNextImage() {
      var current = history[historyPosition];
      upcoming = upcoming.filter(function (url) { return url !== current; });
      if (!upcoming.length) {
        upcoming = imageUrls.filter(function (url) { return url !== current; });
      }
      var index = Math.floor(Math.random() * upcoming.length);
      return upcoming.splice(index, 1)[0];
    }

    function moveSlide(direction, automatic) {
      if (imageUrls.length < 2) return;
      var target = historyPosition + direction;
      if (target < 0) {
        history.unshift(drawNextImage());
        if (history.length > 100) history.pop();
        historyPosition = 0;
      } else if (target >= history.length) {
        history.push(drawNextImage());
        if (history.length > 100) history.shift();
        historyPosition = history.length - 1;
        if (museumNextPage !== null && loadedFolder === selectedFolder && !upcoming.length) {
          museumPage = museumNextPage;
          museumNextPage = null;
          refresh();
        }
      } else {
        historyPosition = target;
      }
      showSlide(history[historyPosition], automatic);
    }

    function removeFadingImage() {
      clearTimeout(fadeTimer);
      if (fadingImage) frame.removeChild(fadingImage);
      fadingImage = null;
    }

    function collageFor(url, layout) {
      var count = Math.min(collageCounts[layout], imageUrls.length);
      var saved = collageHistory.find(function (entry) {
        return entry.url === url && entry.layout === layout && entry.urls.length === count
          && entry.urls.every(function (image) { return imageUrls.indexOf(image) !== -1; });
      });
      if (saved) return saved.urls;
      var last = displayedCollage ? displayedCollage.urls : [];
      var available = imageUrls.filter(function (image) { return image !== url; });
      var fresh = available.filter(function (image) { return last.indexOf(image) === -1; });
      var urls = [url];
      while (urls.length < count) {
        var pool = fresh.length ? fresh : available;
        var image = pool.splice(Math.floor(Math.random() * pool.length), 1)[0];
        if (pool === fresh) available.splice(available.indexOf(image), 1);
        urls.push(image);
      }
      collageHistory.push({url: url, layout: layout, urls: urls});
      if (collageHistory.length > 100) collageHistory.shift();
      return urls;
    }

    function buildCollage(layout, images, revisions) {
      var slide = document.createElement('div');
      slide.className = 'collage-slide';
      slide.setAttribute('data-layout', layout);
      slide.setAttribute('data-count', images.length);
      images.forEach(function (image, index) {
        var tile = document.createElement('div');
        tile.className = 'collage-tile';
        tile.appendChild(image);
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'collage-favorite';
        button.hidden = true;
        button.setAttribute('data-tile-revision', revisions[index] || '');
        button.setAttribute('data-tile-number', index + 1);
        var star = document.createElement('span');
        star.setAttribute('aria-hidden', 'true');
        button.appendChild(star);
        button.addEventListener('click', function () { changeFavorite(button); });
        tile.appendChild(button);
        slide.appendChild(tile);
      });
      return slide;
    }

    function activeSlide() {
      return displayedCollage ? displayedCollage.slide : displayedImage;
    }

    function setDisplayedCollage(collage) {
      displayedCollage = collage;
      if (collage) frame.setAttribute('data-collage', '');
      else frame.removeAttribute('data-collage');
    }

    function showSlide(url, automatic) {
      if (!url) return;
      var layout = collageCounts[matSelect.value] ? matSelect.value : null;
      var urls = layout ? collageFor(url, layout) : [url];
      var sameSlide = layout
        ? displayedCollage && displayedCollage.layout === layout && displayedCollage.urls.join('|') === urls.join('|')
        : !displayedCollage && displayedImage && displayedImage.getAttribute('src') === url;
      clearTimeout(slideTimer);
      var currentLoad = ++imageLoadNumber;
      pendingAutomatic = false;
      if (sameSlide) {
        loadingImage = false;
        scheduleNextSlide();
        return;
      }

      loadingImage = true;
      pendingAutomatic = !!automatic;
      var pictures = [];
      var pending = urls.length;
      var attempted = urls.slice();
      var artistView = selectedFolder.indexOf('@artist:') === 0;
      var retryProvider = artistView || /[?&]museumSource=(chicago|rijks)(?:&|$)/.test(url);
      var remaining = layout || retryProvider ? imageUrls.filter(function (candidate) {
        return /[?&]museum=/.test(candidate) && !/[?&]museumSource=met(?:&|$)/.test(candidate)
          && attempted.indexOf(candidate) === -1;
      }) : [];
      urls.forEach(loadTile);

      function loadTile(imageUrl, index) {
        var image = new Image();
        image.alt = 'Bild aus dem Bilderordner';
        image.onload = function () { finish(image, index); };
        image.onerror = function () { finish(null, index); };
        image.src = imageUrl;
      }

      function finish(image, index) {
        if (currentLoad !== imageLoadNumber) return;
        if (!image && remaining.length && attempted.length < urls.length + 8
            && /[?&]museum=/.test(urls[index]) && (artistView || !/[?&]museumSource=met(?:&|$)/.test(urls[index]))) {
          var replacement = remaining.splice(Math.floor(Math.random() * remaining.length), 1)[0];
          attempted.push(replacement);
          if (retryProvider && !layout) {
            history[historyPosition] = replacement;
            url = replacement;
          }
          urls[index] = replacement;
          loadTile(replacement, index);
          return;
        }
        pictures[index] = image;
        pending -= 1;
        if (pending) return;
        loadingImage = false;
        pendingAutomatic = false;
        if (!pictures.some(Boolean)) {
          showStatus('Das Bild konnte nicht geladen werden.');
          scheduleNextSlide();
          return;
        }
        var images = pictures.filter(Boolean);
        var nextImage = images[0];
        var loadedUrls = urls.filter(function (_, tile) { return !!pictures[tile]; });
        var slide = layout ? buildCollage(layout, images, loadedUrls.map(imageRevision)) : nextImage;
        removeFadingImage();
        fadingImage = activeSlide();
        if (fadingImage) {
          slide.classList.add('faded');
          fadingImage.setAttribute('aria-hidden', 'true');
        }
        frame.insertBefore(slide, credit);
        displayedImage = nextImage;
        setDisplayedCollage(layout ? {
          layout: layout, slide: slide,
          urls: loadedUrls
        } : null);
        updateFavorite(null, false);
        var artwork = !layout && /[?&]museum=([0-9]+)/.exec(url);
        setImageCredit(artwork && artwork[1], null, artworkSource(url));
        imageNavigation.hidden = false;
        fitImage();
        status.hidden = true;
        updateImageColors(nextImage);
        applyRandomColor();
        if (fadingImage) {
          window.getComputedStyle(slide).opacity;
          slide.classList.remove('faded');
          fadingImage.classList.add('faded');
          fadeTimer = setTimeout(removeFadingImage, 850);
        }
        scheduleNextSlide();
      }
    }

    function updateSlideshow(urls) {
      if (JSON.stringify(urls) === JSON.stringify(imageUrls)) {
        var currentUrl = history[historyPosition];
        var retryMuseum = currentUrl && /[?&]museum=/.test(currentUrl)
          && !displayedCollage && displayedImage && displayedImage.getAttribute('src') !== currentUrl;
        if (urls.length && (!displayedImage || retryMuseum) && !loadingImage) {
          if (currentUrl && /[?&]museum=/.test(currentUrl) && urls.length > 1) {
            currentUrl = history[historyPosition] = drawNextImage();
          }
          showSlide(currentUrl);
        }
        if (!urls.length) showStatus(emptySlideshowText());
        return;
      }

      var oldUrls = imageUrls;
      var current = history[historyPosition];
      imageUrls = urls;
      updateNavigationButtons(urls.length > 1);
      if (!urls.length) {
        clearTimeout(slideTimer);
        imageLoadNumber += 1;
        loadingImage = false;
        pendingAutomatic = false;
        history = [];
        historyPosition = -1;
        upcoming = [];
        removeFadingImage();
        if (activeSlide()) frame.removeChild(activeSlide());
        setDisplayedCollage(null);
        displayedImage = null;
        collageHistory = [];
        updateFavorite(null, false);
        imageNavigation.hidden = true;
        credit.hidden = true;
        updateImageColors(null);
        showStatus(emptySlideshowText());
        return;
      }

      if (urls.indexOf(current) === -1) {
        collageHistory = [];
        var firstImage = urls[Math.floor(Math.random() * urls.length)];
        history = [firstImage];
        historyPosition = 0;
        upcoming = [];
        showSlide(firstImage);
        return;
      }

      function isAvailable(url) { return urls.indexOf(url) !== -1; }
      var previous = history.slice(0, historyPosition).filter(isAvailable);
      var following = history.slice(historyPosition + 1).filter(isAvailable);
      history = previous.concat([current], following);
      historyPosition = previous.length;
      upcoming = upcoming.filter(isAvailable).concat(urls.filter(function (url) {
        return oldUrls.indexOf(url) === -1;
      }));
      if (collageCounts[matSelect.value]) showSlide(current);
      else scheduleNextSlide();
    }

    function emptySlideshowText() {
      if (selectedFolder === favoritesFolder) return 'Keine Favoriten verfügbar.';
      return isMuseumFolder() || selectedFolder === museumSearchFolder
        ? 'Keine verfügbaren Werke gefunden.' : 'Im Bilderordner liegt noch kein JPG oder PNG.';
    }

    var catalogRetry;
    function refresh() {
      clearTimeout(catalogRetry);
      var currentRequest = ++requestNumber;
      var request = new XMLHttpRequest();
      var url = '/aktuelles-bild?ordner=' + encodeURIComponent(selectedFolder);
      if (remote) {
        url += '&foldersOnly=1';
      } else if (selectedFolder === museumSearchFolder) {
        url += '&museumQuery=' + encodeURIComponent(museumQuery);
      } else if (isMuseumFolder()) {
        url += '&museumPage=' + museumPage + '&museumTypes=' + encodeURIComponent(museumTypes);
      }
      request.open('GET', url);
      if (selectedFolder === favoritesFolder || selectedFolder === museumSearchFolder) request.setRequestHeader('X-Frame-AI', '1');
      request.timeout = !remote && selectedFolder === museumSearchFolder ? 40000 : !remote && isMuseumFolder() ? 14000 : 5000;
      request.onload = function () {
        if (currentRequest !== requestNumber) return;
        if (request.status !== 200) {
          showStatus('Der Bilderordner ist gerade nicht erreichbar.');
          return;
        }
        var state = JSON.parse(request.responseText);
        updateFolders(state.folders, remote ? selectedFolder : state.folder, state.artistCounts);
        if (remote && remoteSettingsLoaded) menu.hidden = false;
        if (!remote) {
          if (state.museumPage !== undefined) {
            if (selectedFolder === museums.rijks && !state.images.length &&
                state.museumNextPage && state.museumNextPage < 10000) {
              museumPage = state.museumNextPage;
              catalogRetry = setTimeout(refresh, 1500);
              return;
            }
            if (loadedMuseumPage !== state.museumPage) {
              var current = history[historyPosition];
              museumPreviousUrl = loadedFolder === state.folder && current && /[?&]museum=/.test(current) ? current : null;
              loadedMuseumPage = state.museumPage;
            }
            if (museumPreviousUrl && state.images.indexOf(museumPreviousUrl) === -1) state.images.push(museumPreviousUrl);
            museumPage = state.museumPage;
            museumNextPage = state.museumNextPage;
          } else {
            loadedMuseumPage = undefined;
            museumNextPage = null;
            museumPreviousUrl = null;
          }
          loadedFolder = state.folder;
          updateSlideshow(state.images);
          if (state.artistPending) catalogRetry = setTimeout(refresh, 3000);
        }
      };
      request.onerror = request.ontimeout = function () {
        if (currentRequest === requestNumber) showStatus('Die Verbindung zum Bilderordner ist unterbrochen.');
      };
      request.send();
    }

    function syncSources(activeFolder) {
      var choice = activeFolder;
      if (choice === museumSearchFolder) {
        museumPresetButtons.forEach(function (preset) {
          if (museumQuery && matchesMuseumPreset(preset, museumQuery)) choice = '@preset:' + preset.textContent;
        });
      }
      sourceFields.forEach(function (field) {
        if (field.value === choice && field.selectedIndex > 0) return;
        field.value = choice;
        if (field.selectedIndex < 0) field.selectedIndex = 0;
      });
    }

    function updateFolders(folders, activeFolder, counts) {
      var incoming = JSON.stringify(folders);
      if (folderList !== incoming) {
        folderList = incoming;
        sourceFields.forEach(function (field) { field.options.length = 1; });
        sourceFields[0].add(new Option('Hauptordner', ''));
        folders.forEach(function (folder) {
          var group = 0;
          var label = folder;
          if (museumFolders.indexOf(folder) !== -1) {
            group = 1;
            if (folder === museumFolder) label = 'Cleveland Museum';
          } else if (folder.indexOf('@artist:') === 0) {
            group = 2;
            label = folder.slice(8);
          } else if (folder === favoritesFolder || folder === museumSearchFolder ||
                     folder === 'Meisterwerke' || folder === 'Italienische Meister') {
            group = 3;
            if (folder === favoritesFolder) label = 'Favoriten';
            if (folder === museumSearchFolder) label = 'Motivsuche';
          }
          sourceFields[group].add(new Option(label, folder));
        });
        museumPresetButtons.forEach(function (preset) {
          sourceFields[3].add(new Option(preset.textContent, '@preset:' + preset.textContent));
        });
      }
      if (counts) {
        var artists = sourceFields[2].options;
        for (var i = 1; i < artists.length; i++) {
          var option = artists[i];
          var count = counts[option.value];
          if (typeof count !== 'number') continue;
          var text = option.value.slice(8) + ' (' + count + ')';
          if (option.text !== text) option.text = text;
        }
      }
      syncSources(activeFolder);
      if (!remote && selectedFolder !== activeFolder) {
        selectedFolder = activeFolder;
        updateMuseumTypes();
        writeSetting('ordner', activeFolder);
      }
    }

    function showStatus(message) {
      if (displayedImage) return;
      status.textContent = message;
      status.hidden = false;
    }

    var sharedSelects = {
      passepartout: 'mat-mode',
      kantenbreite: 'edge-width',
      kantenlicht: 'edge-light',
      innenabstand: 'photo-gap',
      bildgroesse: 'photo-size',
      struktur: 'mat-texture',
      bildintervall: 'slide-interval',
      bildfarbton: 'image-color-mode',
      'innenabstand-pastell-helligkeit': 'innenabstand-pastell-helligkeit',
      'pastell-helligkeit': 'pastell-helligkeit',
      'innenabstand-bildfarbton': 'gap-image-mode'
    };
    var presetSelect = document.getElementById('frame-preset');
    var presets = {
      art: {
        passepartout: 'on', kantenbreite: 'medium', innenabstand: 'extra-wide-4x',
        bildgroesse: 'large', struktur: 'paper'
      },
      photo: {kantenbreite: 'none', innenabstand: 'none'}
    };
    presetSelect.addEventListener('change', function () {
      var preset = presets[presetSelect.value];
      if (preset) Object.keys(preset).forEach(function (key) {
        var select = document.getElementById(sharedSelects[key]);
        if (select.value === preset[key]) return;
        select.value = preset[key];
        notifyChange(select);
      });
      if (!keyboardMode) presetSelect.blur();
      showMenu();
    });
    menu.addEventListener('change', updatePresetSelection);
    updatePresetSelection();

    function updatePresetSelection() {
      var matching = Object.keys(presets).filter(function (name) {
        return Object.keys(presets[name]).every(function (key) {
          return document.getElementById(sharedSelects[key]).value === presets[name][key];
        });
      });
      presetSelect.value = matching[0] || '';
    }

    var sharedCheckboxes = {
      'zufall-standard': randomStandard,
      'zufall-bild': randomImage,
      'innenabstand-zufall-weiss': gapRandomWhite,
      'innenabstand-zufall-bild': gapRandomImage
    };

    function controlId() {
      return Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
    }

    function controlRequest(method, path, payload, callback) {
      var request = new XMLHttpRequest();
      request.open(method, path);
      request.timeout = path.indexOf('/aktuelles-bild?') === 0 ? 40000 : path === '/api/tv-power' ? 8000 : 3500;
      request.setRequestHeader('X-Frame-AI', '1');
      if (payload) request.setRequestHeader('Content-Type', 'application/json');
      request.onload = function () {
        var response = null;
        if (request.status === 200) {
          try { response = JSON.parse(request.responseText); } catch (error) {}
        }
        callback(request.status, response);
      };
      request.onerror = request.ontimeout = function () { callback(0, null); };
      request.send(payload ? JSON.stringify(payload) : null);
    }

    function imageRevision(url) {
      var match = url && /[?&]revision=([a-f0-9]{64})/.exec(url);
      return match ? match[1] : null;
    }

    function renderFavorite(button, revision, selected) {
      var key = revision || '';
      if (button.getAttribute('data-favorite-revision') !== key) button.removeAttribute('data-error');
      button.setAttribute('data-favorite-revision', key);
      button.hidden = !revision;
      button.firstElementChild.textContent = selected ? '★' : '☆';
      button.setAttribute('aria-pressed', String(!!selected));
      var action = selected ? 'Aus Favoriten entfernen' : 'Zu Favoriten hinzufügen';
      var tile = button.getAttribute('data-tile-number');
      button.setAttribute('aria-label', tile ? 'Bild ' + tile + ' · ' + action : action);
      button.title = button.getAttribute('data-error') === 'true'
        ? 'Favorit konnte nicht gespeichert werden. Erneut versuchen.' : action;
    }

    function updateFavorite(revision, selected) {
      renderFavorite(favoriteButton, revision, selected);
    }

    function updateCollageFavorites(display) {
      if (!displayedCollage) return;
      var keys = (display && display.collage) || [];
      var favorites = (display && display.collageFavorites) || [];
      Array.prototype.forEach.call(displayedCollage.slide.querySelectorAll('.collage-favorite'), function (button) {
        var revision = button.getAttribute('data-tile-revision');
        renderFavorite(button, keys.indexOf(revision) !== -1 ? revision : null, favorites.indexOf(revision) !== -1);
      });
    }

    function changeFavorite(button) {
      var revision = button.getAttribute('data-favorite-revision');
      if (!revision || button.disabled) return;
      var selected = button.getAttribute('aria-pressed') === 'true';
      button.removeAttribute('data-error');
      button.disabled = true;
      controlRequest('POST', '/api/favorites', {revision: revision, favorite: !selected}, function (code, response) {
        button.disabled = false;
        if (button.getAttribute('data-favorite-revision') !== revision) return;
        var error = code !== 200 || !response;
        button.setAttribute('data-error', String(error));
        renderFavorite(button, revision, error ? selected : response.favorite);
      });
      showMenu();
    }
    favoriteButton.addEventListener('click', function () { changeFavorite(favoriteButton); });

    function enqueueControl(message) {
      message.id = controlId();
      controlOutbox.push(message);
      sendControls();
    }

    function sendControls() {
      if (controlSending || !controlOutbox.length) return;
      controlSending = true;
      var message = controlOutbox[0];
      controlRequest('POST', '/api/controls', message, function (code) {
        controlSending = false;
        if (code === 200) {
          controlOutbox.shift();
          if (remote && message.settings && !Object.keys(controlChanges).length) {
            sendStatus.textContent = 'Update gesendet';
          }
          sendControls();
          return;
        }
        if (code >= 400 && code < 500) {
          controlOutbox.shift();
          if (remote && message.settings) {
            Object.keys(message.settings).forEach(function (key) {
              if (controlChanges[key] === undefined) controlChanges[key] = message.settings[key];
            });
            sendUpdate.disabled = false;
            sendStatus.textContent = 'Senden fehlgeschlagen';
          }
          sendControls();
          return;
        }
        if (remote && message.settings) sendStatus.textContent = 'Warte auf Verbindung …';
        setTimeout(sendControls, 1200);
      });
    }

    function flushControlChanges() {
      clearTimeout(controlSendTimer);
      if (!Object.keys(controlChanges).length) return;
      var settings = controlChanges;
      controlChanges = {};
      if (remote) {
        sendUpdate.disabled = true;
        sendStatus.textContent = 'Wird gesendet …';
      }
      enqueueControl({settings: settings});
    }

    function sendControlCommand(command) {
      enqueueControl({command: command});
    }

    function importLocalControls() {
      var local = {};
      Object.keys(sharedSelects).concat(Object.keys(sharedCheckboxes), [
        'ordner', 'wiedergabe', 'hintergrund', 'hintergrund-quelle', 'innenabstand-farbe', 'museum-arten', 'museum-motiv',
        'museum-sucharten'
      ]).forEach(function (key) {
        var value = readSetting(key);
        if (value !== null) local[key] = value;
      });
      if (local.bildintervall === '0' && !local.wiedergabe) local.wiedergabe = 'pause';
      if (Object.keys(local).length) enqueueControl({settings: local, initial: true});
    }

    function notifyChange(select) {
      var event = document.createEvent('Event');
      event.initEvent('change', true, false);
      select.dispatchEvent(event);
    }

    function applyControlSettings(settings) {
      applyingControls = true;
      try {
        // The checkbox events save pairs of settings, so apply their values together.
        var outerRandomChanged = false;
        var gapRandomChanged = false;
        Object.keys(sharedCheckboxes).forEach(function (key) {
          if (settings[key] === undefined) return;
          var checkbox = sharedCheckboxes[key];
          var checked = settings[key] === 'on';
          if (checkbox.checked === checked) return;
          checkbox.checked = checked;
          if (checkbox === randomStandard || checkbox === randomImage) outerRandomChanged = true;
          else gapRandomChanged = true;
        });
        Object.keys(sharedSelects).forEach(function (key) {
          var select = document.getElementById(sharedSelects[key]);
          var value = settings[key];
          if (key === 'bildintervall' && legacyIntervals[value]) value = legacyIntervals[value];
          if (key === 'struktur' && value === 'none') value = 'paper';
          if (!value || select.value === value) return;
          var previous = select.value;
          select.value = value;
          if (select.value) notifyChange(select);
          else select.value = previous;
        });
        if (settings.wiedergabe && paused !== (settings.wiedergabe === 'pause')) {
          setPaused(settings.wiedergabe === 'pause');
        }
        var typesChanged = setMuseumTypes(settings['museum-arten'] || 'Painting');
        var newQuery = settings['museum-motiv'] || '';
        var queryChanged = newQuery !== museumQuery;
        var newSearchTypes = settings['museum-sucharten'] || 'Painting';
        var searchTypesChanged = newSearchTypes !== museumSearchTypes;
        if (remote && searchTypesChanged && selectedMuseumSearchTypes() === museumSearchTypes) {
          updateMuseumSearchTypes(newSearchTypes);
        }
        museumSearchTypes = newSearchTypes;
        if (queryChanged && remote) {
          var input = document.getElementById('museum-query');
          if (input.value === museumQuery) input.value = newQuery;
        }
        museumQuery = newQuery;
        var folderChanged = settings.ordner !== undefined && settings.ordner !== selectedFolder;
        if (queryChanged && !folderChanged) syncSources(selectedFolder);
        if (folderChanged) {
          selectedFolder = settings.ordner;
          resetMuseumPage();
          syncSources(selectedFolder);
          updateMuseumTypes();
        }
        if (folderChanged || (!remote && ((isMuseumFolder() && typesChanged) ||
            (selectedFolder === museumSearchFolder && (queryChanged || searchTypesChanged))))) {
          clearTimeout(slideTimer);
          refresh();
        }
        if (settings.hintergrund && (settings.hintergrund !== manualColor
            || (settings['hintergrund-quelle'] === 'bild') !== manualImageColor)) {
          manualColor = settings.hintergrund;
          manualImageColor = settings['hintergrund-quelle'] === 'bild';
          if (!randomStandard.checked && !randomImage.checked) setMatColor(manualColor);
        }
        if (outerRandomChanged) {
          if (!randomStandard.checked && !randomImage.checked) setMatColor(manualColor);
          else applyRandomColor();
        }
        if (settings['innenabstand-farbe'] && settings['innenabstand-farbe'] !== gapColorChoice) {
          gapColorChoice = settings['innenabstand-farbe'];
          updateGapColor();
        }
        if (gapRandomChanged) applyRandomGapColor();
        Object.keys(settings).forEach(function (key) { cacheSetting(key, settings[key]); });
      } finally {
        applyingControls = false;
      }
    }

    function setRemoteStatus(state, message) {
      var indicator = document.getElementById('remote-status');
      if (indicator.getAttribute('data-state') !== state) indicator.setAttribute('data-state', state);
      if (indicator.textContent !== message) indicator.textContent = message;
    }

    function setupRemotePower() {
      var button = document.getElementById('remote-power');
      var message = document.getElementById('remote-power-message');
      var state = 'unknown';
      var pending = null;
      var expires = 0;
      var reading = false;
      var sending = false;
      button.hidden = false;

      function showMessage(text) {
        message.textContent = text;
        message.hidden = !text;
      }

      function render() {
        var label = state === 'on' ? 'Frame TV ausschalten' :
          state === 'off' ? 'Frame TV einschalten' :
          state === 'disabled' ? 'TV-Steuerung nicht eingerichtet' : 'TV-Status nicht verfügbar';
        button.disabled = !!pending || (state !== 'on' && state !== 'off');
        button.setAttribute('data-state', state);
        button.setAttribute('aria-label', label);
        button.title = label;
      }

      function poll() {
        if (reading || sending) return;
        reading = true;
        controlRequest('GET', '/api/tv-power', null, function (status, response) {
          reading = false;
          if (sending) return;
          state = status === 200 && response ? response.state : 'unknown';
          if (pending && state === pending) {
            pending = null;
            showMessage('');
          } else if (pending && Date.now() >= expires) {
            pending = null;
            showMessage('Home Assistant hat den neuen TV-Status noch nicht bestätigt.');
          }
          render();
        });
      }

      button.addEventListener('click', function () {
        if (button.disabled) return;
        pending = state === 'on' ? 'off' : 'on';
        expires = Date.now() + 25000;
        showMessage(pending === 'on' ? 'Frame TV wird eingeschaltet …' : 'Frame TV wird ausgeschaltet …');
        render();
        sending = true;
        controlRequest('POST', '/api/tv-power', {state: pending}, function (status) {
          sending = false;
          if (status !== 200) {
            pending = null;
            showMessage('TV-Befehl konnte nicht bestätigt werden.');
          }
          poll();
        });
      });
      poll();
      setInterval(poll, 5000);
    }

    function updateRemoteDisplay(display, hasPendingChanges) {
      var canNavigate = !!(display && display.canNavigate);
      updateNavigationButtons(canNavigate);
      var palettes = display ? JSON.stringify([display.frequent, display.diverse]) : '';
      if (reportedPalettes !== palettes) {
        reportedPalettes = palettes;
        frequentImageColors = display ? display.frequent : [];
        diverseImageColors = display ? display.diverse : [];
        renderBackgroundImageColors();
        renderGapImageColors();
      }
      if (!hasPendingChanges) {
        var outer = display ? display.outer : manualColor;
        if (currentColor !== outer) setMatColor(outer);
        reportedGapColor = display ? display.inner : null;
      }
      updateGapColor();
      if (display && display.collage && display.collage.length) {
        updateRemoteCollage(display.collageLayout, display.collage);
      } else {
        updateRemotePreview(display && display.preview, display && (display.museumArtwork || display.museum),
          display && display.location, display && display.museumSource);
      }
      if (!display) {
        setRemoteStatus('waiting', 'Frame TV nicht verbunden');
      } else if (!display.preview) {
        setRemoteStatus('waiting', 'Frame TV verbunden · Vorschau wartet auf ein Bild');
      } else {
        setRemoteStatus('connected', 'Frame TV verbunden');
      }
    }

    function artworkSource(url) {
      var match = /[?&]museumSource=(met|commons|chicago|rijks)(?:&|$)/.exec(url);
      return match ? match[1] : 'cleveland';
    }

    function setImageCredit(artwork, location, source) {
      if (source !== 'commons' && !museums[source]) source = 'cleveland';
      var museumName = source === 'commons' ? 'Wikimedia Commons' : museums[source];
      var key = artwork ? source + ':' + artwork : (location ? 'location:' + location : '');
      if (key === creditedArtwork) {
        credit.hidden = !key;
        return;
      }
      creditedArtwork = key;
      creditTitle.textContent = '';
      creditByline.textContent = location || '';
      creditSource.textContent = artwork ? museumName : '';
      credit.hidden = !key;
      if (!artwork || !/^[0-9]+$/.test(String(artwork))) return;
      controlRequest('GET', '/api/artwork?id=' + artwork + '&source=' + source, null, function (code, caption) {
        if (key !== creditedArtwork || code !== 200 || !caption) return;
        creditTitle.textContent = caption.title || '';
        creditByline.textContent = [caption.artist, caption.date].filter(Boolean).join(' · ');
        creditSource.textContent = [caption.technique, caption.museum || museumName].filter(Boolean).join(' · ');
        fitImage();
      });
    }

    function cancelCollageFetch() {
      if (!collageFetch) return;
      var pending = collageFetch;
      collageFetch = null;
      pending.requests.forEach(function (request) { request.abort(); });
    }

    function clearRemoteCollage() {
      if (!displayedCollage) return;
      frame.removeChild(displayedCollage.slide);
      setDisplayedCollage(null);
    }

    function updateRemoteCollage(layout, keys) {
      var key = layout + ':' + keys.join(',');
      if (key === shownPreviewKey || (collageFetch && collageFetch.key === key)) return;
      if (previewFetch) {
        previewFetch.request.abort();
        previewFetch = null;
      }
      cancelCollageFetch();
      var batch = {key: key, requests: []};
      collageFetch = batch;
      var pictures = [];
      var remaining = keys.length;
      keys.forEach(function (tile, index) {
        var request = new XMLHttpRequest();
        batch.requests.push(request);
        request.open('GET', '/api/preview?key=' + encodeURIComponent(tile));
        request.responseType = 'blob';
        request.timeout = 16000;
        request.setRequestHeader('X-Frame-AI', '1');
        request.onload = function () {
          if (collageFetch !== batch) return;
          if (request.status !== 200 || !request.response || !request.response.size) {
            finish(null, index);
            return;
          }
          var image = new Image();
          image.alt = 'Bild der aktuellen Collage';
          var objectUrl = window.URL.createObjectURL(request.response);
          image.onload = image.onerror = function (event) {
            window.URL.revokeObjectURL(objectUrl);
            finish(event.type === 'load' ? image : null, index);
          };
          image.src = objectUrl;
        };
        request.onerror = request.ontimeout = function () { finish(null, index); };
        request.send();
      });
      function finish(image, index) {
        if (collageFetch !== batch) return;
        pictures[index] = image;
        remaining -= 1;
        if (remaining) return;
        collageFetch = null;
        var images = pictures.filter(Boolean);
        if (!images.length) return;
        clearRemoteCollage();
        previewImage.hidden = true;
        previewImage.removeAttribute('src');
        if (previewObjectUrl) window.URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = null;
        var slide = buildCollage(layout, images, keys.filter(function (_, tile) { return !!pictures[tile]; }));
        frame.insertBefore(slide, credit);
        setDisplayedCollage({slide: slide});
        displayedImage = images[0];
        setImageCredit(null);
        updateFavorite(null, false);
        shownPreviewKey = key;
        preview.hidden = false;
        fitImage();
      }
    }

    function updateRemotePreview(key, artwork, location, source) {
      cancelCollageFetch();
      var container = document.getElementById('remote-preview');
      var image = document.getElementById('remote-preview-image');
      if (previewFetch && previewFetch.key !== key) {
        previewFetch.request.abort();
        previewFetch = null;
      }
      if (!key) {
        clearRemoteCollage();
        container.hidden = true;
        displayedImage = null;
        previewArtwork = null;
        previewMuseumSource = null;
        previewLocation = null;
        setImageCredit(null);
        image.removeAttribute('src');
        if (previewObjectUrl) window.URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = null;
        shownPreviewKey = null;
        return;
      }
      if (key === shownPreviewKey || previewFetch) return;
      var request = new XMLHttpRequest();
      previewFetch = {key: key, request: request};
      request.open('GET', '/api/preview?key=' + encodeURIComponent(key));
      request.responseType = 'blob';
      request.timeout = artwork ? 16000 : 3500;
      request.setRequestHeader('X-Frame-AI', '1');
      request.onload = function () {
        if (!previewFetch || previewFetch.request !== request) return;
        previewFetch = null;
        if (request.status !== 200 || !request.response || !request.response.size) return;
        if (previewObjectUrl) window.URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = window.URL.createObjectURL(request.response);
        previewArtwork = artwork;
        previewMuseumSource = source;
        previewLocation = location;
        image.src = previewObjectUrl;
        shownPreviewKey = key;
        container.hidden = false;
      };
      request.onerror = request.ontimeout = function () {
        if (previewFetch && previewFetch.request === request) previewFetch = null;
      };
      request.send();
    }

    function reportDisplay() {
      if (displayReporting) return;
      if (reportedImage === displayedImage && Date.now() - lastReportAt < 2000) return;
      reportedImage = displayedImage;
      lastReportAt = Date.now();
      var source = displayedImage && displayedImage.getAttribute('src');
      var collage = displayedCollage;
      var revision = imageRevision(source);
      var artwork = source && /[?&]museum=([0-9]+)/.exec(source);
      var payload = {
        device: displayId,
        frequent: frequentImageColors,
        diverse: diverseImageColors,
        inner: currentGapColor,
        outer: currentColor,
        canNavigate: imageUrls.length > 1,
        imageRevision: revision
      };
      if (collage) {
        payload.collageLayout = collage.layout;
        payload.collage = collage.urls.map(imageRevision);
      }
      if (artwork) {
        payload.museumArtwork = Number(artwork[1]);
        payload.museumSource = artworkSource(source);
      }
      displayReporting = true;
      controlRequest('POST', '/api/display', payload, function (code, report) {
        displayReporting = false;
        if (code === 200 && report && collage && displayedCollage === collage) {
          updateCollageFavorites(report);
        }
        if (!displayedCollage && !artwork && code === 200 && report && report.preview === payload.imageRevision
            && displayedImage && displayedImage.getAttribute('src') === source) {
          setImageCredit(null, report.location);
          fitImage();
        }
      });
    }

    function pollControls() {
      if (controlPolling) return;
      controlPolling = true;
      var imageUrl = !remote && !displayedCollage && displayedImage && displayedImage.getAttribute('src');
      var revision = imageRevision(imageUrl);
      var path = '/api/controls' + (revision ? '?revision=' + revision : '');
      controlRequest('GET', path, null, function (code, snapshot) {
        controlPolling = false;
        if (!snapshot) {
          if (remote) {
            updateNavigationButtons(false);
            updateRemotePreview(null);
            updateFavorite(null, false);
            setRemoteStatus('error', code === 403 ? 'Fernbedienung nur im Heimnetz verfügbar.' : 'Keine Verbindung zu frame.AI.');
          }
          return;
        }
        var hasPendingChanges = controlOutbox.length > 0 || Object.keys(controlChanges).length > 0;
        if (!hasPendingChanges) {
          applyControlSettings(snapshot.settings);
        }
        if (remote) {
          var activeMotif = snapshot.settings.ordner === museumSearchFolder && snapshot.settings['museum-motiv'];
          museumPresetButtons.forEach(function (preset) {
            preset.setAttribute('aria-pressed', String(!!activeMotif && matchesMuseumPreset(preset, activeMotif)));
          });
          remoteSettingsLoaded = true;
          if (folderList !== undefined) menu.hidden = false;
          playbackButton.disabled = false;
          updateRemoteDisplay(snapshot.display, hasPendingChanges);
          var display = snapshot.display;
          var previewReady = display && !display.collage && display.preview && display.preview === shownPreviewKey &&
            previewImage.complete && previewImage.naturalWidth;
          updateFavorite(previewReady ? display.preview : null, previewReady && display.favorite);
          updateCollageFavorites(display);
          return;
        }
        if (!revision || (displayedImage && displayedImage.getAttribute('src') === imageUrl)) {
          updateFavorite(revision, snapshot.favorite);
        }
        var version = snapshot.epoch + ':' + snapshot.favoritesVersion;
        if (version !== favoritesVersion) {
          if (favoritesVersion !== undefined && selectedFolder === favoritesFolder) refresh();
          favoritesVersion = version;
        }
        if (commandEpoch !== snapshot.epoch) {
          commandEpoch = snapshot.epoch;
          commandSequence = snapshot.sequence;
        }
        reportDisplay();
        if (loadedFolder !== selectedFolder || loadingImage) return;
        // Consume one press after the previous image has loaded.
        snapshot.commands.some(function (command) {
          if (command[0] <= commandSequence) return false;
          commandSequence = command[0];
          moveSlide(command[1] === 'previous' ? -1 : 1);
          return true;
        });
      });
    }

    function enableRemotePullToRefresh(reloadPage) {
      var content = document.querySelector('.remote-content');
      var hint = document.getElementById('remote-refresh-hint');
      var minimumPull = 80;
      var gesture = null;
      var ready = false;

      function resetPull() {
        gesture = null;
        ready = false;
        hint.hidden = true;
      }

      document.addEventListener('touchstart', function (event) {
        resetPull();
        if (event.touches.length !== 1 || content.scrollTop > 1 ||
            (window.visualViewport && window.visualViewport.scale > 1) ||
            event.target.closest('input, select, textarea')) return;
        var touch = event.touches[0];
        gesture = { x: touch.clientX, y: touch.clientY };
      }, { passive: true });

      document.addEventListener('touchmove', function (event) {
        if (!gesture) return;
        if (event.touches.length !== 1 || !event.cancelable || content.scrollTop > 1) {
          resetPull();
          return;
        }
        var touch = event.touches[0];
        var down = touch.clientY - gesture.y;
        var across = Math.abs(touch.clientX - gesture.x);
        if (down < -8 || across > Math.max(12, down)) {
          resetPull();
          return;
        }
        ready = down >= minimumPull;
        hint.hidden = down < 12;
        if (down <= 0) return;
        event.preventDefault();
        hint.textContent = ready ? 'Loslassen zum Neuladen' : 'Zum Neuladen ziehen';
      }, { passive: false });

      document.addEventListener('touchend', function (event) {
        var reload = ready && event.touches.length === 0;
        resetPull();
        if (reload) reloadPage();
      }, { passive: true });
      document.addEventListener('touchcancel', resetPull, { passive: true });
    }

    function selectedMuseumSearchTypes() {
      return museumSearchTypeBoxes.filter(function (box) { return box.checked; })
        .map(function (box) { return box.value; }).join(',');
    }

    function updateMuseumSearchTypes(value) {
      var selected = value.split(',');
      museumSearchTypeBoxes.forEach(function (box) {
        box.checked = selected.indexOf(box.value) !== -1;
        box.disabled = box.checked && selected.length === 1;
      });
    }

    function matchesMuseumPreset(preset, term) {
      var names = [preset.textContent.toLowerCase()].concat((preset.getAttribute('data-aliases') || '').split(','));
      return names.indexOf(term.toLowerCase()) !== -1;
    }

    function setupMuseumSearch() {
      var form = document.getElementById('museum-search-form');
      var field = document.getElementById('museum-query');
      var feedback = document.getElementById('museum-search-status');
      var submit = form.querySelector('button[type="submit"]');
      form.hidden = false;
      updateMuseumSearchTypes(museumSearchTypes);
      museumSearchTypeBoxes.forEach(function (box) {
        box.addEventListener('change', function () {
          updateMuseumSearchTypes(selectedMuseumSearchTypes());
        });
      });

      function search() {
        var term = field.value.trim().replace(/\\s+/g, ' ');
        if (!term) {
          feedback.textContent = 'Suchmotiv eingeben.';
          field.focus();
          return;
        }
        if (museumPresetButtons.some(function (preset) {
          return matchesMuseumPreset(preset, term);
        })) updateMuseumSearchTypes('Painting');
        var types = selectedMuseumSearchTypes();
        submit.disabled = true;
        museumPresetButtons.forEach(function (preset) { preset.disabled = true; });
        feedback.textContent = 'Alle vier Museen werden durchsucht …';
        var path = '/aktuelles-bild?ordner=' + encodeURIComponent(museumSearchFolder) +
          '&museumQuery=' + encodeURIComponent(term) + '&museumTypes=' + encodeURIComponent(types);
        controlRequest('GET', path, null, function (code, response) {
          submit.disabled = false;
          museumPresetButtons.forEach(function (preset) { preset.disabled = false; });
          if (code !== 200 || !response) {
            feedback.textContent = 'Die Museumssuche ist gerade nicht erreichbar.';
            return;
          }
          if (!response.images.length) {
            feedback.textContent = 'Keine verfügbaren Werke gefunden.';
            return;
          }
          museumQuery = term;
          museumSearchTypes = types;
          selectedFolder = museumSearchFolder;
          updateFolders(response.folders, selectedFolder, response.artistCounts);
          updateMuseumTypes();
          delete controlChanges.ordner;
          delete controlChanges['museum-motiv'];
          delete controlChanges['museum-sucharten'];
          sendUpdate.disabled = !Object.keys(controlChanges).length;
          enqueueControl({settings: {'ordner': selectedFolder, 'museum-motiv': term, 'museum-sucharten': types}});
          feedback.textContent = response.images.length + ' Werke gefunden' +
            (response.unavailable.length ? ' · ' + response.unavailable.join(', ') + ' gerade nicht verfügbar' : '') + '.';
        });
      }

      form.addEventListener('submit', function (event) {
        event.preventDefault();
        if (!submit.disabled) search();
      });
      museumPresetButtons.forEach(function (preset) {
        preset.addEventListener('click', function () {
          field.value = preset.textContent;
          search();
        });
      });
    }

    if (remote) {
      playbackButton.disabled = true;
      setupRemotePower();
      setupMuseumSearch();
      var previewImage = document.getElementById('remote-preview-image');
      preview.appendChild(frame);
      frame.insertBefore(previewImage, credit);
      status.hidden = true;
      previewImage.addEventListener('load', function () {
        clearRemoteCollage();
        previewImage.hidden = false;
        displayedImage = previewImage;
        imageNavigation.hidden = false;
        status.hidden = true;
        setImageCredit(previewArtwork, previewLocation, previewMuseumSource);
        fitImage();
      });
      if (window.ResizeObserver) new ResizeObserver(fitImage).observe(preview);
      var actions = document.getElementById('remote-actions');
      actions.insertBefore(document.getElementById('navigation-row'), document.getElementById('live-update').parentNode);
      function reloadRemotePage() {
        window.location.reload();
      }
      document.getElementById('remote-reload').addEventListener('click', reloadRemotePage);
      enableRemotePullToRefresh(reloadRemotePage);
      sendUpdate.addEventListener('click', flushControlChanges);
      try { liveUpdate.checked = window.localStorage.getItem('frame-ai-live-update') === 'on'; } catch (error) {}
      liveUpdate.addEventListener('change', function () {
        try { window.localStorage.setItem('frame-ai-live-update', liveUpdate.checked ? 'on' : 'off'); } catch (error) {}
        if (liveUpdate.checked) flushControlChanges();
        else clearTimeout(controlSendTimer);
      });
    }
    else importLocalControls();
    refresh();
    pollControls();
    setInterval(function () {
      checkPointerResume();
      pollControls();
    }, 1000);
    window.addEventListener('resize', fitImage);
    setInterval(refresh, 15000);
  }());
</script>
</body>
</html>
""".encode("utf-8")

REMOTE_PAGE = PAGE.replace(b"<title>frame.AI Local</title>", b"<title>frame.AI Local Fernbedienung</title>", 1).replace(
    b"<body>", b'<body class="remote">', 1
).replace(b'<html lang="de" class="cursor-hidden">', b'<html lang="de" class="remote-page">', 1)

DISPLAY_TEST = b"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<title>frame.AI - Bildschirmtest</title>
<style>html, body { height: 100%; margin: 0; background: #353535; cursor: none; }</style>
<body></body>
</html>
"""


@lru_cache(maxsize=16384)
def photo_digest(path, _revision):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as photo:
        return hashlib.file_digest(photo, "sha256").digest()


def image_catalog(folder):
    candidates = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith(".") or Path(entry.name).suffix.lower() not in IMAGE_TYPES:
                continue
            try:
                details = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(details.st_mode) and details.st_size:
                candidates.append((details.st_mtime_ns, entry.name, details.st_size, details.st_ctime_ns))

    sizes = Counter(image[2] for image in candidates)
    seen = set()
    catalog = {}
    for image in sorted(candidates, reverse=True):
        _, name, size, _ = image
        path = folder / name
        revision = hashlib.sha256(repr(image).encode("utf-8")).hexdigest()
        if sizes[size] > 1:
            try:
                digest = photo_digest(path, revision)
            except OSError:
                continue
            if digest in seen:
                continue
            seen.add(digest)
        catalog[revision] = path
    return catalog


class ImageCatalogCache:
    def __init__(self):
        self.catalogs = {}
        self.lock = threading.Lock()

    def cached(self, folder):
        entry = self.catalogs.get(folder)
        return entry[1] if entry is not None else None

    def get(self, folder, refresh):
        cached = self.catalogs.get(folder)
        if cached is not None and (not refresh or time.monotonic() - cached[0] < 15):
            return cached[1]
        with self.lock:
            cached = self.catalogs.get(folder)
            if cached is not None and (not refresh or time.monotonic() - cached[0] < 15):
                return cached[1]
            images = image_catalog(folder)
            if len(self.catalogs) >= 32 and folder not in self.catalogs:
                self.catalogs.pop(next(iter(self.catalogs)))
            self.catalogs[folder] = (time.monotonic(), images)
            return images


class HomeAssistantNoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class FramePower:
    def __init__(self, base_url, token):
        url = urlsplit(base_url)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.path.rstrip("/") or url.query or url.fragment):
            raise ValueError("FRAME_AI_HA_URL muss eine HTTPS-Adresse ohne Pfad sein")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.opener = build_opener(HomeAssistantNoRedirect)

    def request(self, path, data=None):
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
        if data is not None:
            data = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(self.base_url + path, data=data, headers=headers)
        with self.opener.open(request, timeout=6) as response:
            return json.load(response)

    def state(self):
        entity = self.request(f"/api/states/{FRAME_TV_ENTITY}")
        if not isinstance(entity, dict):
            raise ValueError("Invalid Home Assistant response")
        status = entity.get("state")
        if status in ("off", "standby"):
            return "off"
        if status in ("on", "idle", "playing", "paused", "buffering"):
            return "on"
        return "unknown"

    def set_state(self, state):
        action = {"on": "turn_on", "off": "turn_off"}[state]
        self.request(f"/api/services/media_player/{action}", {"entity_id": FRAME_TV_ENTITY})


class FrameHandler(BaseHTTPRequestHandler):
    def send_content(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code="-", size="-"):
        pass

    def favorite_catalog(self, folders):
        favorites = self.server.controls.favorite_images()
        photos = {image for image in favorites if isinstance(image, Path)}
        photo_folders = {image.parent for image in photos}
        allowed_folders = {self.server.folder, *folders.values()}
        revisions = {}
        for folder in photo_folders & allowed_folders:
            try:
                catalog = self.server.image_catalogs.get(folder, refresh=True)
            except FileNotFoundError:
                continue
            revisions.update((image, revision) for revision, image in catalog.items() if image in photos)
        images = {}
        for image in favorites:
            if isinstance(image, MuseumWork):
                images[museum_revision(image.object_id, image.source)] = image
            elif image in revisions and not image.is_symlink() and image.is_file():
                images[revisions[image]] = image
        return images

    def control_peer(self):
        peer = ipaddress.ip_address(self.client_address[0])
        if peer == self.server.control_proxy:
            forwarded = self.headers.get("X-Forwarded-For", "").rsplit(",", 1)[-1].strip()
            return ipaddress.ip_address(forwarded)
        return peer

    def control_request_allowed(self, require_header=True):
        if require_header and self.headers.get("X-Frame-AI") != "1":
            return False
        try:
            peer = self.control_peer()
            host = urlsplit("//" + self.headers.get("Host", ""))
            origin = self.headers.get("Origin")
            if origin:
                origin = urlsplit(origin)
                if origin.scheme not in ("http", "https") or origin.netloc.lower() != host.netloc.lower():
                    return False
            if host.hostname != self.server.control_hostname and host.hostname != "localhost":
                address = ipaddress.ip_address(host.hostname)
                if not (address.is_private or address.is_loopback):
                    return False
        except ValueError:
            return False
        return (peer.is_private or peer.is_loopback) and not peer.is_unspecified

    def do_POST(self):
        if self.path not in ("/api/controls", "/api/display", "/api/favorites", "/api/tv-power"):
            self.send_error(404)
            return
        if not self.control_request_allowed():
            self.send_error(403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limit = 245000 if self.path == "/api/display" else 8192
            if not 0 < length <= limit or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request body")
            message = json.loads(self.rfile.read(length))
            if not isinstance(message, dict):
                raise ValueError("Expected an object")
            if self.path == "/api/controls":
                self.server.controls.update(message)
                response = {}
            elif self.path == "/api/favorites":
                response = self.server.controls.set_favorite(message)
            elif self.path == "/api/tv-power":
                if message.get("state") not in ("on", "off"):
                    raise ValueError("Invalid TV state")
                if self.server.frame_power is None:
                    self.send_error(503)
                    return
                self.server.frame_power.set_state(message["state"])
                response = {}
            else:
                agent = self.headers.get("User-Agent", "").lower()
                controls = self.server.controls
                folder = controls.settings.get("ordner", "")
                catalog = (None if folder in MUSEUM_FOLDERS or folder in COMMONS_COLLECTIONS or folder in (FAVORITES_FOLDER, MUSEUM_SEARCH_FOLDER)
                           else self.server.image_catalogs.cached(self.server.folder / folder))
                response = controls.report(message, "tizen" in agent or "smart-tv" in agent, self.control_peer(), catalog)
        except (ValueError, UnicodeError):
            self.send_error(400)
            return
        except OSError:
            self.send_error(503)
            return
        self.send_content(json.dumps(response).encode("utf-8"), "application/json")

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path == "/":
            self.send_content(PAGE, "text/html; charset=utf-8")
            return
        if request.path == "/remote":
            self.send_content(REMOTE_PAGE, "text/html; charset=utf-8")
            return
        if request.path == "/api/tv-power":
            if not self.control_request_allowed():
                self.send_error(403)
                return
            power = self.server.frame_power
            try:
                status = power.state() if power else "disabled"
            except (OSError, ValueError):
                self.send_error(503)
                return
            self.send_content(json.dumps({"state": status}).encode("utf-8"), "application/json")
            return
        if request.path in ("/api/controls", "/api/preview", "/api/artwork"):
            if not self.control_request_allowed():
                self.send_error(403)
                return
            if request.path == "/api/artwork":
                params = parse_qs(request.query)
                artwork_id = params.get("id", [""])[0]
                source = params.get("source", ["cleveland"])[0]
                if not re.fullmatch(r"[1-9][0-9]{0,8}", artwork_id) or source not in ART_SOURCES:
                    self.send_error(404)
                    return
                try:
                    caption = artwork_caption(MuseumWork(source, int(artwork_id)))
                except (OSError, HTTPException, ValueError, KeyError, TypeError):
                    self.send_error(502, "Museum caption unavailable")
                    return
                self.send_content(json.dumps(caption, ensure_ascii=False).encode("utf-8"), "application/json")
                return
            if request.path == "/api/preview":
                key = parse_qs(request.query).get("key", [""])[0]
                photo = self.server.controls.preview(key) if REVISION.fullmatch(key) else None
                if isinstance(photo, MuseumWork):
                    self.send_museum_photo(photo, "web")
                    return
                if photo is None or photo.is_symlink() or not photo.is_file():
                    self.send_error(404)
                    return
                if Image is None:
                    self.send_photo(photo)
                    return
                try:
                    preview = preview_bytes(photo, key)
                except (OSError, ValueError, Image.DecompressionBombError):
                    self.send_error(404)
                    return
                self.send_content(preview, "image/jpeg")
                return
            revision = parse_qs(request.query).get("revision", [""])[0]
            body = json.dumps(self.server.controls.snapshot(revision)).encode("utf-8")
            self.send_content(body, "application/json")
            return
        if request.path == "/test":
            self.send_content(DISPLAY_TEST, "text/html; charset=utf-8")
            return
        if request.path == f"/{FAVICON_FILE.name}":
            try:
                favicon = FAVICON_FILE.read_bytes()
            except OSError:
                self.send_error(404)
                return
            self.send_content(favicon, "image/png")
            return
        if request.path == f"/{FONT_FILE.name}":
            try:
                font = FONT_FILE.read_bytes()
            except OSError:
                self.send_error(404)
                return
            self.send_content(font, "font/ttf")
            return
        if request.path not in ("/aktuelles-bild", "/bild"):
            self.send_error(404)
            return

        params = parse_qs(request.query)
        selected_folder = params.get("ordner", [""])[0]
        root = self.server.folder
        is_state_request = request.path == "/aktuelles-bild"

        source = MUSEUM_FOLDERS.get(selected_folder)
        if selected_folder == FAVORITES_FOLDER and (not is_state_request or not self.control_request_allowed()):
            self.send_error(404)
            return
        if selected_folder == MUSEUM_SEARCH_FOLDER:
            self.send_error(404)
            return
        if not is_state_request and source:
            artwork = params.get("museum", [""])[0]
            revision = museum_revision(artwork, source)
            if not re.fullmatch(r"[1-9][0-9]{0,8}", artwork) or params.get("revision") != [revision]:
                self.send_error(404)
            else:
                work = MuseumWork(source, int(artwork))
                if self.send_museum_photo(work, "print"):
                    self.server.controls.remember_image(self.control_peer(), revision, work)
            return

        artist_pending = False
        museum_offset = 0
        museum_next = None
        unavailable = []
        try:
            if is_state_request:
                with os.scandir(root) as entries:
                    folders = {
                        entry.name: root / entry.name for entry in entries
                        if not entry.name.startswith(".")
                        and entry.name not in {"@eaDir", "#recycle"}
                        and entry.is_dir(follow_symlinks=False)
                    }
                folders.update(dict.fromkeys(MUSEUM_FOLDERS))
                folders.update(dict.fromkeys(COMMONS_COLLECTIONS))
                folders[FAVORITES_FOLDER] = None
            else:
                if not valid_setting("ordner", selected_folder) or selected_folder.startswith(".") or selected_folder in {"@eaDir", "#recycle"}:
                    self.send_error(404)
                    return
                path = root / selected_folder
                if selected_folder and (path.is_symlink() or not path.is_dir()):
                    self.send_error(404)
                    return
                folders = {selected_folder: path}
            if selected_folder and selected_folder not in folders:
                if not is_state_request:
                    self.send_error(404)
                    return
                selected_folder = ""
            if is_state_request and params.get("foldersOnly") == ["1"]:
                images = {}
            elif selected_folder in COMMONS_COLLECTIONS:
                images = {museum_revision(key, "commons"): MuseumWork("commons", key)
                          for key in COMMONS_COLLECTIONS[selected_folder]}
                if selected_folder.startswith("@artist:"):
                    extras, unavailable, artist_pending = artist_catalog(selected_folder[8:])
                    for work in additional_paintings(selected_folder, extras):
                        images[museum_revision(work.object_id, work.source)] = work
            elif selected_folder == FAVORITES_FOLDER:
                images = self.favorite_catalog(folders)
            elif selected_folder == MUSEUM_SEARCH_FOLDER:
                saved_query = self.server.controls.settings.get("museum-motiv", "")
                query = params.get("museumQuery", [saved_query])[0]
                saved_types = self.server.controls.settings.get("museum-sucharten", DEFAULT_MUSEUM_TYPES)
                types = params.get("museumTypes", [saved_types])[0]
                if (query and not valid_setting("museum-motiv", query)) or not valid_setting("museum-sucharten", types):
                    self.send_error(400)
                    return
                if query:
                    kinds = (DEFAULT_MUSEUM_TYPES,) if museum_search_preset(query) else tuple(sorted(types.split(",")))
                    images, unavailable = museum_search(query, kinds, int(time.time() // 30))
                else:
                    images = {}
            elif source:
                offset = params.get("museumPage", ["0"])[0]
                saved_types = self.server.controls.settings.get("museum-arten", DEFAULT_MUSEUM_TYPES)
                types = params.get("museumTypes", [saved_types])[0]
                if not re.fullmatch(r"[0-9]{1,6}", offset) or not valid_setting("museum-arten", types):
                    self.send_error(400)
                    return
                museum_offset = int(offset)
                kinds = types.split(",")
                if source in NEW_PROVIDERS:
                    if museum_offset >= 10000:
                        museum_offset = 0
                    images, museum_next = provider_catalog(source, museum_offset, tuple(kinds), int(time.time() // 3600))
                elif source == "met":
                    images, museum_offset, museum_next = met_catalog(museum_offset, kinds)
                else:
                    images, museum_next = museum_catalog(museum_offset, kinds)
                    if not images and museum_offset:
                        museum_offset = 0
                        images, museum_next = museum_catalog(0, kinds)
            else:
                images = self.server.image_catalogs.get(folders.get(selected_folder, root), refresh=is_state_request)
        except (OSError, HTTPException, ValueError, TypeError, KeyError):
            self.send_error(503)
            return

        if is_state_request:
            urls = []
            museum_folders = {provider: folder for folder, provider in MUSEUM_FOLDERS.items()}
            for revision, image in images.items():
                folder = selected_folder
                work = image if isinstance(image, MuseumWork) else MuseumWork(source, image) if source else None
                if work:
                    folder = museum_folders[work.source]
                elif selected_folder == FAVORITES_FOLDER:
                    folder = "" if image.parent == root else image.parent.name
                url = "/bild?" + urlencode({"revision": revision, "ordner": folder})
                if work:
                    url += f"&museum={work.object_id}"
                    if work.source != "cleveland":
                        url += "&museumSource=" + work.source
                urls.append(url)
            state = {
                "url": urls[0] if urls else None,
                "images": urls,
                "folders": sorted(folders, key=str.casefold),
                "artistCounts": {},
                "folder": selected_folder,
            }
            if museum_next is not None:
                state.update(museumPage=museum_offset, museumNextPage=museum_next)
            if selected_folder.startswith("@artist:"):
                state.update(artistPending=artist_pending, unavailable=unavailable)
                if params.get("foldersOnly") != ["1"]:
                    state["artistCounts"][selected_folder] = len(urls)
            if selected_folder == MUSEUM_SEARCH_FOLDER:
                state["unavailable"] = unavailable
            self.send_content(json.dumps(state).encode("utf-8"), "application/json")
            return
        revision = params.get("revision", [request.query])[0]
        image = images.get(revision)
        if image is None or image.is_symlink():
            self.send_error(404)
            return

        if self.send_photo(image):
            try:
                self.server.controls.remember_image(self.control_peer(), revision, image)
            except ValueError:
                pass

    def send_museum_photo(self, work, variant):
        if work.source not in ART_SOURCES:
            self.send_error(404)
            return False
        size_limit = 12 * 1024 * 1024
        try:
            hour = int(time.time() // 3600)
            headers = MUSEUM_HEADERS
            if work.source in NEW_PROVIDERS:
                hosts = (IIIF_HOSTS[work.source],) + (COMMONS_HOSTS if work.source == "chicago" else ())
                headers = {"User-Agent": IIIF_HEADERS["User-Agent"]}
                urls = iiif_urls(work, variant, hour)
                timeout = 8
            elif work.source == "commons":
                item = COMMONS_WORKS.get(work.object_id)
                if item is None:
                    self.send_error(404)
                    return
                hosts = COMMONS_HOSTS
                headers = {"User-Agent": "frame.AI/1.0 (https://github.com/christianspuller/frame-ai-local)"}
                timeout = 10
                urls = [item.url]
                if "/commons/thumb/" in item.url:
                    small = item.url.replace("/1920px-", "/960px-")
                    urls = [small, item.url] if variant == "web" else [item.url, small]
            elif work.source == "met":
                urls = met_image_urls(met_object(work.object_id, hour))
                if variant == "web":
                    urls.reverse()
                hosts = MET_IMAGE_HOSTS
                timeout = 8
            else:
                assets = museum_artwork(work.object_id, hour)["images"]
                sizes = ("print", "web") if variant == "print" else ("web", "print")
                urls = [
                    asset["url"] for size in sizes
                    if (asset := assets.get(size)) and asset.get("url")
                    and int(asset.get("filesize") or 0) <= size_limit
                ]
                hosts = (MUSEUM_CDN,)
                timeout = 4
            for url in urls:
                try:
                    if not valid_museum_image_url(url, hosts):
                        continue
                    with urlopen(Request(url, headers=headers), timeout=timeout) as response:
                        if not valid_museum_image_url(response.geturl(), hosts) or response.headers.get_content_type() != "image/jpeg":
                            continue
                        if int(response.headers.get("Content-Length", "0")) > size_limit:
                            continue
                        body = response.read(size_limit + 1)
                    if body.startswith(b"\xff\xd8") and len(body) <= size_limit:
                        self.send_content(body, "image/jpeg")
                        return True
                except (OSError, HTTPException, ValueError):
                    continue
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            pass
        self.send_error(502, "Museum image unavailable")
        return False

    def send_photo(self, image):
        try:
            image_file = image.open("rb")
        except OSError:
            self.send_error(404)
            return False

        with image_file:
            self.send_response(200)
            self.send_header("Content-Type", IMAGE_TYPES[image.suffix.lower()])
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            shutil.copyfileobj(image_file, self.wfile)
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ordner", type=Path, help="Ordner mit JPG- oder PNG-Bildern")
    parser.add_argument("--port", type=int, default=8765, help="HTTP-Port (Standard: 8765)")
    parser.add_argument("--host", default="0.0.0.0", help="Adresse, an der der Server lauscht")
    args = parser.parse_args()
    folder = args.ordner.expanduser().resolve()
    if not folder.is_dir():
        parser.error(f"Ordner nicht gefunden: {folder}")
    if not 1 <= args.port <= 65535:
        parser.error("Der Port muss zwischen 1 und 65535 liegen.")

    try:
        server = ThreadingHTTPServer((args.host, args.port), FrameHandler)
        state_file = os.environ.get("FRAME_AI_STATE_FILE")
        state_path = Path(state_file) if state_file else None
        favorites_path = state_path.with_name("favorites.json") if state_path else Path.home() / ".frame-ai-favorites.json"
        server.controls = SharedControls(state_path, favorites_path, folder)
        server.control_hostname = os.environ.get("FRAME_AI_HOSTNAME", "")
        proxy = os.environ.get("FRAME_AI_PROXY")
        server.control_proxy = ipaddress.ip_address(proxy) if proxy else None
        ha_url = os.environ.get("FRAME_AI_HA_URL")
        ha_token = os.environ.get("FRAME_AI_HA_TOKEN", "").strip()
        server.frame_power = FramePower(ha_url, ha_token) if ha_url and ha_token else None
    except (OSError, ValueError) as error:
        parser.error(f"Server konnte nicht starten: {error}")

    server.folder = folder
    server.image_catalogs = ImageCatalogCache()
    with server:
        url_host = "localhost" if args.host == "0.0.0.0" else args.host
        print(f"Bilderordner: {folder}", flush=True)
        print(f"Bilderrahmen: http://{url_host}:{args.port}/", flush=True)
        if args.host == "0.0.0.0":
            print(f"Am TV die IP-Adresse dieses Rechners mit Port {args.port} öffnen.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
