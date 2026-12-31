<div align="center">
  <img src="data/openstd.png" width="140" alt="Το logo του OpenStd">
  <h1>OpenStd</h1>
  <p><b>Roblox Studio στο Linux, με λιγότερη RAM και το place σου με ένα κλικ.</b></p>
  <p><a href="README.md">English</a> · Ελληνικά</p>
</div>

<p align="center"><img src="docs/screenshot.png" width="820" alt="Το παράθυρο του OpenStd: αριστερά εκκίνηση και μνήμη, δεξιά ρυθμίσεις"></p>

Το OpenStd είναι launcher και πίνακας ελέγχου για το Roblox Studio που τρέχει με το
[Stud](https://github.com/CatPieLeaf/Stud). Ανοίγει κατευθείαν το place σου, δείχνει πόση μνήμη πιάνει το
Studio και βγάζει από τη RAM όση δεν χρησιμοποιεί.

Δεν αλλάζει και δεν αντικαθιστά το ίδιο το Roblox Studio.

## Τι κάνει

- **Ανοίγει το place σου** με ένα κλικ, χωρίς την αρχική σελίδα του Studio
- **Δείχνει τη μνήμη ζωντανά**: RAM, συμπιεσμένη μνήμη και γράφημα πέντε λεπτών
- **Καθαρίζει αυτόματα** την αδρανή μνήμη όσο δουλεύεις, με όριο που βάζεις εσύ
- **Διακόπτης για το Script Analysis**, το μεγαλύτερο κέρδος σε places με πολλά scripts
- **Γραφικά του Studio**: ποιότητα, MSAA, γρασίδι, ουρανός, φωτισμός
- **Προφίλ**: Ελαφρύ, Ισορροπία, Ποιότητα
- **Ρυθμίσεις του Stud**: FPS στο παρασκήνιο, GameMode, MangoHud

## Μετρήσεις

Από ένα laptop (i5-12450H, 16 GB RAM, RTX 3050, CachyOS). Σε εσένα θα διαφέρουν.

| Δοκιμή | Πριν | Μετά |
|---|---|---|
| Μεγάλο place (309.000 instances, περίπου 5.000 scripts) με κλειστό Script Analysis: συνολική μνήμη | 16,3 GB | 5,6 GB |
| Το template Modern City μετά από 4 playtests, με καθαρισμό: RAM | 4,5 GB | 3,2 GB |

Η «συνολική» μετράει και τη συμπιεσμένη μνήμη. Η «RAM» είναι μόνο ό,τι μένει στη RAM.

## Τι χρειάζεται

- Linux με cgroup v2 και systemd (οι περισσότερες σημερινές διανομές)
- Swap, κατά προτίμηση zram
- Το [Stud](https://flathub.org/apps/io.github.catpieleaf.Stud) από το Flathub, με το Studio ανοιγμένο τουλάχιστον μία φορά
- Python 3 με PyGObject και pycairo, GTK 4, libadwaita 1.4 ή νεότερο

Τα πακέτα για κάθε διανομή είναι στο [αγγλικό README](README.md#requirements).
Έχει δοκιμαστεί μόνο σε CachyOS.

## Εγκατάσταση

```bash
git clone https://github.com/real69xaros/OpenStd.git
cd OpenStd
./install.sh
```

Μετά άνοιξε το **OpenStd** από το μενού εφαρμογών. Μπαίνει στον φάκελό σου και δεν θέλει root.
Για ενημέρωση τρέξε `git pull` και ξανά `./install.sh`. Για αφαίρεση τρέξε `./uninstall.sh`.

### Βάλε το place σου

Κατέβα στο **Place** και συμπλήρωσε όνομα, Place ID και Universe ID. Το Place ID είναι ο αριθμός στο URL του
place. Για το Universe ID, άνοιξε το παιχνίδι στο
[Creator Dashboard](https://create.roblox.com/dashboard/creations): είναι ο αριθμός σε εκείνο το URL.

## Εντολές

| Εντολή | Τι κάνει |
|---|---|
| `openstd run` | Ανοίγει το Studio και καθαρίζει την αδρανή μνήμη όσο είναι ανοιχτό |
| `openstd free` | Καθαρίζει τώρα |
| `openstd status` | Δείχνει πόση μνήμη πιάνει το Studio |

Αν δεν βρίσκει την εντολή, γράψε `~/.local/bin/openstd`.

## Πώς δουλεύει

**Καθαρισμός.** Το Studio κρατάει μνήμη αφού σταματήσεις ένα playtest. Κάθε 15 δευτερόλεπτα το OpenStd το
ελέγχει, και αν είναι πάνω από το όριο ζητάει από τον πυρήνα (cgroup v2 `memory.reclaim`) να μεταφέρει έως
256 MB αδρανούς μνήμης στο swap. Με zram μένει στη RAM, συμπιεσμένη. Δεν χάνεται τίποτα: ό,τι ξαναχρειαστεί
διαβάζεται πίσω. Αν το Studio διαβάζει πολλά πίσω, το OpenStd σταματάει για λίγο, για να μη σε καθυστερεί.

**Script Analysis.** Το Studio ελέγχει στο παρασκήνιο κάθε script για λάθη. Σε places με χιλιάδες scripts αυτό
μπορεί να πιάσει πολλά GB. Όταν είναι κλειστό, δεν βλέπεις αυτές τις προειδοποιήσεις όσο γράφεις κώδικα.

**Ρυθμίσεις.** Το OpenStd αλλάζει τα αρχεία ρυθμίσεων του Stud και του Studio, και μόνο όταν είναι κλειστά.

## Καλό να ξέρεις

- Πολύ χαμηλό όριο μπορεί να φέρει κολλήματα. Τα 2500 MB είναι καλή αρχή.
- Το Roblox μπορεί να αγνοήσει κάποιες ρυθμίσεις γραφικών.
- Οι ρυθμίσεις του Stud ισχύουν και για το Roblox Player.
- Τα πολύ μεγάλα places θέλουν πάντα αρκετή μνήμη. Βοηθάει να βγάλεις παλιά backups από το `ServerStorage`.

## Άδεια

[MIT](LICENSE). Το OpenStd δεν έχει σχέση με τη Roblox Corporation ή με το Stud.
