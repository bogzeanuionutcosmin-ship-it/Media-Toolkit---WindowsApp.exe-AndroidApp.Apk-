# Windows 78

Parțială Rapid eșantionează integral până la 18 secunde, apoi 8 secunde inițiale, 6 secunde finale și câte 6 secunde centrate pe diviziuni interioare. Numărul de diviziuni este dublul duratei în minute împărțite la zece și rotunjite în sus, maximum 16. Pentru 7.07 minute sunt 20 de secunde de eșantionare. La 75 de minute sunt 104 secunde. Fragmentele situate între ferestre pot scăpa. Totală păstrează acoperirea întregii durate. Semnăturile anterioare continuă să fie citite din memorie pentru același mod și aceeași viteză.

Două citiri simultane de metadate per scanare video. Prima încercare folosește un buget redus de sondare. La eroare sau durată absentă se repetă cu limita de 120 s. Dacă discul blochează citirile, timpul efectiv poate depăși limita în timpul închiderii procesului.

Înainte de implementare. Mențin semnăturile existente. Reduc decodarea în Parțială Rapid la ferestre scurte distribuite, cu centru și final. Reîncerc automat o dată metadatele după timeout, limitez citirile concurente de metadate și verific pe date sintetice și în pachetul local.
