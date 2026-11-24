# ⚖️ Rechtlicher Leitfaden: E-Mail-Kooperationsakquise nach § 7 UWG

Dieses Dokument legt die juristischen Grundlagen und die risikominimierte Architektur dar, auf der die **Partnership Intent & Lead Compliance Engine** basiert.

---

## 1. Gesetzliche Ausgangslage (§ 7 Abs. 2 Nr. 2 UWG)

Im deutschen Wettbewerbsrecht gilt für die geschäftliche Kontaktaufnahme per elektronischer Post (E-Mail) der strenge Grundsatz des **Opt-in**:
> *„Eine unzumutbare Belästigung ist stets anzunehmen bei Werbung unter Verwendung eines elektronischen Postfachs, ohne dass eine vorherige ausdrückliche Einwilligung des Adressaten vorliegt [...]“* (§ 7 Abs. 2 Nr. 2 UWG).

### Kernproblem der Kaltakquise
- Die **bloße Angabe einer geschäftlichen E-Mail-Adresse** auf einer Website, im Impressum oder in einer Social-Media-Bio stellt **keine Einwilligung** in den Erhalt unaufgeforderter Werbe- oder Akquise-Mails dar (ständige BGH-Rechtsprechung, vgl. BGH, Urteil v. 17.07.2008 – I ZR 197/05).
- Auch eine bloße **mutmaßliche Einwilligung** reicht bei E-Mail-Werbung im B2B-Bereich grundsätzlich **nicht** aus, wenn kein sachlicher Anlass vorliegt.

---

## 2. Der juristische Differenzierungsfaktor: Die Kooperationseinladung (Invitatio ad offerendum)

Wenn ein Creator, YouTuber oder Website-Betreiber in seinem Profil **öffentlich und ausdrücklich zur Zusendung von Kooperationsangeboten, Research oder Content-Vorschlägen auffordert**, ändert sich die rechtliche Bewertung grundlegend:

1. **Aufforderung zur Angebotsabgabe:**  
   Schreibt ein Creator beispielsweise:  
   > *„Please email me your content partnership proposals to partner@creator.com“*  
   oder  
   > *„Looking for research and data partnerships“*,  
   dann handelt es sich um eine öffentliche Aufforderung an Dritte, genau solche Vorschläge zu unterbreiten.
2. **Keine unverlangte Zusendung:**  
   Die Antwort auf eine öffentlich formulierte Einladung ist keine *unverlangte* Belästigung, sofern das übermittelte Angebot **präzise und deckungsgleich** mit der Einladung ist.
3. **Abgrenzung zu unpassenden Angeboten:**  
   Schreibt ein Influencer hingegen *„Available for paid sponsorships“* und erhält eine unbezahlte Affiliate-Werbung, weicht das Angebot von der Einladung ab. Hier greift wieder das Abmahnrisiko des § 7 UWG.

---

## 3. Die 3 Risikokategorien der Software

| Kategorie | Symbol | Kriterien | Rechtliche Einstufung | Vorgehensweise |
|---|:---:|---|---|---|
| **GRÜN** | 🟢 | Score $\ge 65$, konkrete Einladung zu Content-/Data-Kooperationen per E-Mail | **Sehr gut begründbar** | Freigabe zur Kontaktaufnahme mit passendem Angebot |
| **GELB** | 🟡 | Score $35 - 64$, allgemeine Floskeln (*„Open for business“*, *„Inquiries welcome“*) | **Auslegungsbedürftig** | Manuelle Prüfung & individuelle Formulierung erforderlich |
| **ROT** | 🔴 | Score $< 35$, *„Open for work“*, reines Impressum, oder *„No unsolicited offers“* | **Streng abmahngefährdet** | **Vollständige Kontaktsperre / Blocklist** |

---

## 4. Der 100-Punkte Partnership Intent Score

Das Scoring-Modell bewertet sechs objektive Kriterien:

1. **Ausdrückliche Einladung zu Kooperationen (max. 25 Punkte):**  
   Prüft, ob der Creator explizit Kooperationspartner sucht.
2. **Ausdrückliche Einladung per E-Mail (max. 25 Punkte):**  
   Prüft, ob die Kontaktaufnahme per Mail gewünscht und dafür eine Adresse hinterlegt wurde.
3. **Interesse an Content-Partnerschaften (max. 20 Punkte):**  
   Matcht Formulierungen wie *„Content partnerships“*, *„Trading resources“*, *„Guest submissions“*.
4. **Interesse an Research & Daten (max. 15 Punkte):**  
   Matcht Formulierungen wie *„Research and data“*, *„Market statistics“*, *„Submit your research“*.
5. **Passende thematische Zielgruppe (max. 10 Punkte):**  
   Prüft thematische Deckungsgleichheit (z. B. Trading, Prop Trading, Finanzmärkte).
6. **Aktualität der Kooperationseinladung (max. 5 Punkte):**  
   Bonus für aktuell gepflegte Profile.

---

## 5. Revisionssichere Dokumentationspflichten (§ 7 UWG Audit Trail)

Kommt es zu einer wettbewerbsrechtlichen Abmahnung, liegt die Darlegungs- und Beweislast beim Versender der Nachricht. Die Software speichert daher für jeden Lead folgende Daten unveränderlich ab:

- **Creator Name & Plattform:** Identifikation des Adressaten.
- **Partnership Statement:** Der exakte Wortlaut der gefundenen Einladung.
- **Proof Snippet:** Der Textkontext vor und nach dem Statement.
- **Source URL & Timestamp:** Datum und Uhrzeit des Abrufs.
- **Screenshot-Pfad:** Visueller Nachweis des Profils.
- **Opt-Out Status:** Sofortige und dauerhafte Sperre bei Widerspruch.

---

## 6. Empfohlene Vorgehensweise vor Skalierung (z. B. 10.000 Kontakte)

1. **Muster-Audit mit Fachanwalt für IT-/Wettbewerbsrecht:**  
   Legen Sie einem Anwalt ca. 30 reale Profile (10 Grün, 10 Gelb, 10 Rot) zusammen mit Ihrem Anschreiben vor.
2. **Einhaltung des Opt-Out-Prinzips:**  
   Jede E-Mail muss einen funktionierenden, einfachen Abmeldehinweis enthalten.
3. **Konkreter Bezug im Anschreiben:**  
   Beziehen Sie sich direkt auf das gefundene Statement:  
   *„Hallo [Name], in deiner Kanalbeschreibung lädst du zu Content- und Datenpartnerschaften ein. Wir stellen Trading- und Prop-Firm-Vergleichsdaten bereit...“*
