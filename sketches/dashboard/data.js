// Synthetic demo data (invented names), shared by both dashboard mockups.
window.D = {
  player: { name: "Volker Steiner", club: "TTC Grünwald 1958", ttr: 1627, max: 1689, maxDate: "Nov 2023", since: 2008, start: 1318 },
  curve: [[2008.25,1318],[2008.75,1347],[2009.5,1355],[2010,1372],[2010.5,1389],[2011,1401],[2011.5,1396],[2012,1410],[2012.5,1428],[2013,1441],[2013.5,1455],[2014,1470],[2014.5,1462],[2015,1478],[2015.5,1491],[2016,1503],[2016.5,1495],[2017,1512],[2017.5,1520],[2018,1534],[2018.5,1541],[2019,1556],[2019.5,1562],[2020,1570],[2021,1581],[2021.5,1588],[2022,1602],[2022.5,1595],[2023,1610],[2023.3,1689],[2024,1617],[2024.5,1627],[2025,1610],[2025.5,1593],[2025.75,1608],[2026,1631],[2026.25,1622],[2026.45,1627]], // season 25/26 starts at 2025.5: +34
  season: { name: "2025/26", w: 23, l: 11, delta: 34, oppAvg: 1618, deciding: [7, 3] },
  // expected vs actual win rate by opponent strength (TTR difference buckets)
  expect: [
    { label: "viel stärker", n: 41, exp: 0.27, act: 0.34 },
    { label: "stärker", n: 212, exp: 0.42, act: 0.47 },
    { label: "gleich", n: 486, exp: 0.50, act: 0.52 },
    { label: "schwächer", n: 391, exp: 0.62, act: 0.58 },
    { label: "viel schwächer", n: 118, exp: 0.79, act: 0.74 }
  ],
  form: [1,0,1,1,0,1,0,1,1,0,1,1], // newest first
  seasons: [["18/19",+21],["19/20",+14],["20/21",+11],["21/22",+11],["22/23",+22],["23/24",-12],["24/25",+18],["25/26",+34]],
  rivals: [
    { name: "Jens Meixner", club: "Post SV Ratingstadt", w: 9, l: 5 },
    { name: "Tim Kowalski", club: "SC Kleve 63", w: 10, l: 2 },
    { name: "Kai Hollunder", club: "SV Walsum 04", w: 3, l: 5 }
  ],
  best: { opp: "Robert Dahm", ttr: 1688, score: "3:2", date: "20.07.2025", exp: 0.41 }
};
