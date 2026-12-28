# MediaToolkit 69 — fragmente video

Înainte de implementare. În versiunea 68 căutarea exactă ignoră nivelul ales. Adaug o acțiune video explicită care rulează analiza Strict fără mutări, indiferent de nivelul selectat. Delimitez căutarea binară în interfața video.

Indexul Strict folosește doar două benzi ale amprentei și ordonează după numărul de chei comune, fără poziție temporală, înainte de limita de opt. Voi folosi benzi din ambele direcții ale amprentei și voi favoriza cadre distincte la decalaj constant. Voi păstra verificarea vizuală finală, plafonul de opt verificări suplimentare, fereastra de 60 s și revizuirea manuală. Nicio modificare la detectorul foto sau la criteriile de mutare automată. Testez coliziuni, cadre reordonate, un fragment decupat și acțiunea din interfață, apoi verific pachetul local Windows. Nu public fișiere media sau executabile.
