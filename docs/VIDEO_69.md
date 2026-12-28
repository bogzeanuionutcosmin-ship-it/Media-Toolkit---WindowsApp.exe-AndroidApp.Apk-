# MediaToolkit 69 — fragmente video

Înainte de implementare. În versiunea 68 căutarea exactă ignoră nivelul ales. Adaug o acțiune video explicită care rulează analiza Strict fără mutări, indiferent de nivelul selectat. Delimitez căutarea binară în interfața video.

Indexul Strict folosește doar două benzi ale amprentei și ordonează după numărul de chei comune, fără poziție temporală, înainte de limita de opt. Voi folosi benzi din ambele direcții ale amprentei și voi favoriza cadre distincte la decalaj constant. Voi păstra verificarea vizuală finală, plafonul de opt verificări suplimentare, fereastra de 60 s și revizuirea manuală. Nicio modificare la detectorul foto sau la criteriile de mutare automată. Testez coliziuni, cadre reordonate, un fragment decupat și acțiunea din interfață, apoi verific pachetul local Windows. Nu public fișiere media sau executabile.

## Rezultat Windows

Butonul „Caută fragmente și durate diferite · Strict (fără mutare)” lansează un raport Strict independent de selector. Pentru a vedea rezultatele, deschideți „Verifică perechile din plan” și selectați planul SQLite indicat în raport. Fragmentele identificate exclusiv prin decalaj rămân pentru revizuire.

Indexul temporar folosește benzile 0, 1, 5 și 6, prima poziție a fiecărei chei și prioritate pentru poziții aliniate pe cel puțin două secunde. Ignoră în această selecție duratele cu diferență de cel mult 0,25 s. Repetițiile, scenele comune dincolo de primul minut fără alte ancore, schimbările de viteză și decupajele pot scăpa. Indexul mai mare poate crește consumul de spațiu temporar.

Validare locală pentru bc02b22 pe Windows. 48 de teste trecute în cele șapte module test_windows68, test_duplicate_plan, test_duplicate_review, test_catalog68, test_video69, test_visual_cache și test_visual_transforms. Fragmentul aliniat a avut prioritate față de zece secvențe inversate. Pachet privat cu 1.019 fișiere verificate, diagnostic, acceptanță și pornire GUI trecute. Scurtătura a fost verificată. Fără evaluare exhaustivă a ratei de detecție pe colecții reale.
