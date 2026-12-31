<p align="center"><img src="data/openstd.png" width="140" alt="OpenStd"></p>
<h1 align="center">OpenStd</h1>
<p align="center">Launcher για Roblox και Roblox Studio σε Linux, με ξεχωριστές ρυθμίσεις για το καθένα.<br><a href="README.md">English</a></p>
<p align="center"><img src="docs/screenshot.png" width="820" alt="Το παράθυρο του OpenStd"></p>

Το OpenStd κατεβάζει τις εκδόσεις macOS του Roblox και του Studio από τους servers του Roblox και τις τρέχει με το
[Rosemary](https://github.com/microlift/rosemary). Δεν χρειάζεται Stud, Vinegar ή Wine.

Μέτρηση σε ένα laptop (i5-12450H, RTX 3050 4 GB, 2560x1440), ακίνητος σε βαρύ place με το ίδιο place ανοιχτό στο Studio:
45-54 FPS με κοινές ρυθμίσεις, περίπου 190-203 με το προφίλ «Μέγιστα FPS» (μισή ανάλυση και τα χαμηλότερα γραφικά).

## Τι κάνει

- **Ξεχωριστές ρυθμίσεις για Roblox και Studio.** Το Studio μπορεί να μένει στα 5 FPS στο παρασκήνιο, για να έχει το παιχνίδι την κάρτα.
- **Εικόνα:** ανάλυση με μεγέθυνση, συγχρονισμός, όριο FPS, παραγωγή καρέ με OpenFG, επιλογή κάρτας για κάθε πρόγραμμα.
- **Γραφικά:** ποιότητα, υφές, μοντέλα, MSAA, γρασίδι, ουρανός, φωτισμός. Γράφονται μόνο flags που επιτρέπει το Roblox.
- **Μνήμη:** συμπιέζει ό,τι δεν χρησιμοποιεί το Studio (zram) και κλείνει το Script Analysis, που τρώει πολλά GB σε places με χιλιάδες scripts.
- **Ρυθμίσεις για ένα μόνο place:** κάθε place μπορεί να έχει δικό του προφίλ. Το «Ρεκόρ FPS» έχει μικρό παράθυρο και τη χαμηλότερη εικόνα.
- **Περισσότερα καρέ σε αναμονή:** τα FPS δεν κολλάνε πια σε πολλαπλάσιο των Hz της οθόνης.
- **Places, προφίλ, εξαγωγή και εισαγωγή**, σύνδεσμοι `roblox:` και αρχεία `.rbxl`.
- Το login μένει στο keyring του συστήματος όσο το Roblox είναι κλειστό.

## Εγκατάσταση

```bash
git clone https://github.com/real69xaros/OpenStd.git
```

```bash
./OpenStd/install.sh
```

Η πρώτη εγκατάσταση χτίζει το Rosemary και παίρνει αρκετά λεπτά. Τι χρειάζεται, οι εντολές και οι άδειες είναι στο [αγγλικό README](README.md).
Το OpenStd δεν είναι φτιαγμένο ούτε εγκεκριμένο από το Roblox.
