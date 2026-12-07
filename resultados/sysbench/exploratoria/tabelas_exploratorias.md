# Tabelas exploratórias da campanha Sysbench — Exploratória (não pré-registrada)

Geradas por `scripts/analise_sysbench_exploratoria.py` no commit `e3c6cd5` (worktree limpa: True) em 2026-12-07T16:52:08+00:00. Nada aqui substitui a análise primária (`tabelas.md`). Bootstrap percentil, 10000 reamostragens, semente 20261206.

## E1. EPS agregado: diferença relativa com IC de Bonferroni — Exploratória (não pré-registrada)

Mesmas reamostragens do IC 95% primário; Bonferroni = 98,75% (4 comparações).

| N | Dif. rel. (%) | IC 95% sem correção | IC 98,75% (Bonferroni) |
|---|---|---|---|
| 1 | 0,05 | [-0,06; 0,17] | [-0,08; 0,21] |
| 4 | 0,66 | [0,08; 1,24] | [-0,08; 1,40] |
| 16 | 0,84 | [0,18; 1,50] | [0,01; 1,66] |
| 64 | 0,78 | [0,13; 1,45] | [-0,08; 1,63] |

## E2. EPS agregado (eventos/s) por sessão — Exploratória (não pré-registrada)

| N | S1 L-DVMM | S2 L-QEMU | S3 L-QEMU | S4 L-DVMM |
|---|---|---|---|---|
| 1 | 3.250,0 [3.245,6; 3.252,7] | 3.251,4 [3.250,6; 3.252,3] | 3.247,4 [3.240,7; 3.251,4] | 3.252,0 [3.251,4; 3.252,6] |
| 4 | 11.601,3 [11.592,9; 11.609,8] | 11.491,0 [11.471,7; 11.510,5] | 11.772,0 [11.737,8; 11.809,1] | 11.814,8 [11.795,1; 11.841,0] |
| 16 | 11.320,1 [11.309,5; 11.330,3] | 11.215,8 [11.202,2; 11.229,0] | 11.506,6 [11.486,8; 11.528,1] | 11.592,8 [11.566,6; 11.618,8] |
| 64 | 10.908,8 [10.882,1; 10.950,0] | 10.819,3 [10.776,8; 10.880,9] | 11.071,3 [11.045,3; 11.102,3] | 11.152,4 [11.133,8; 11.171,7] |

## E2. CPU total do host, média na janela (%) por sessão — Exploratória (não pré-registrada)

| N | S1 L-DVMM | S2 L-QEMU | S3 L-QEMU | S4 L-DVMM |
|---|---|---|---|---|
| 1 | 8,63 [8,58; 8,67] | 8,62 [8,60; 8,64] | 8,69 [8,64; 8,76] | 8,67 [8,66; 8,69] |
| 4 | 33,52 [33,50; 33,55] | 33,61 [33,58; 33,64] | 33,69 [33,63; 33,76] | 33,65 [33,60; 33,74] |
| 16 | 33,56 [33,51; 33,61] | 33,62 [33,58; 33,66] | 33,65 [33,62; 33,67] | 33,61 [33,61; 33,62] |
| 64 | 33,57 [33,53; 33,61] | 33,64 [33,60; 33,70] | 33,69 [33,64; 33,74] | 33,66 [33,63; 33,70] |

## E2. RAM disponível média: janela − baseline (MiB) por sessão — Exploratória (não pré-registrada)

| N | S1 L-DVMM | S2 L-QEMU | S3 L-QEMU | S4 L-DVMM |
|---|---|---|---|---|
| 1 | 20,0 [5,5; 34,3] | -3,5 [-7,2; 0,1] | -10,3 [-15,2; -5,4] | 16,2 [-4,3; 36,3] |
| 4 | -30,0 [-46,5; -13,5] | -4,8 [-10,1; 1,3] | -14,2 [-23,9; -6,2] | -8,7 [-17,3; 0,2] |
| 16 | -113,9 [-139,9; -88,7] | -16,3 [-19,9; -12,9] | -13,7 [-19,8; -6,9] | -148,2 [-172,5; -121,7] |
| 64 | -719,6 [-764,9; -683,3] | -98,8 [-212,7; -37,5] | -90,7 [-191,7; -35,9] | -719,2 [-759,0; -682,2] |

## E2. RAM disponível mínima na janela (MiB) por sessão — Exploratória (não pré-registrada)

| N | S1 L-DVMM | S2 L-QEMU | S3 L-QEMU | S4 L-DVMM |
|---|---|---|---|---|
| 1 | 7.150,2 [7.089,0; 7.221,1] | 6.838,3 [6.795,7; 6.883,6] | 6.916,2 [6.820,7; 7.069,3] | 6.924,2 [6.826,5; 7.052,0] |
| 4 | 7.199,5 [7.154,3; 7.247,7] | 6.850,9 [6.813,1; 6.892,5] | 6.898,5 [6.804,8; 7.043,5] | 6.860,9 [6.798,0; 6.927,8] |
| 16 | 7.031,6 [6.978,5; 7.087,6] | 6.837,2 [6.799,1; 6.876,5] | 6.847,0 [6.810,0; 6.889,3] | 6.766,7 [6.715,9; 6.823,0] |
| 64 | 6.554,1 [6.488,3; 6.640,4] | 6.819,8 [6.778,6; 6.863,5] | 6.830,3 [6.790,7; 6.875,4] | 6.261,7 [6.176,1; 6.360,3] |

## E3. Diferença entre as sessões do mesmo backend (2ª − 1ª) — Exploratória (não pré-registrada)

| Métrica | Backend | N | 1ª | 2ª | 2ª − 1ª [IC 95%] | % [IC 95%] |
|---|---|---|---|---|---|---|
| eps_agregado | L-DVMM | 1 | 3.250,01 | 3.252,03 | 2,02 [-0,80; 6,37] | 0,06 [-0,02; 0,20] |
| eps_agregado | L-DVMM | 4 | 11.601,28 | 11.814,78 | 213,50 [191,45; 240,81] | 1,84 [1,65; 2,08] |
| eps_agregado | L-DVMM | 16 | 11.320,12 | 11.592,82 | 272,70 [244,46; 300,90] | 2,41 [2,16; 2,66] |
| eps_agregado | L-DVMM | 64 | 10.908,75 | 11.152,36 | 243,61 [199,28; 278,40] | 2,23 [1,82; 2,56] |
| eps_agregado | L-QEMU | 1 | 3.251,44 | 3.247,43 | -4,01 [-10,86; 0,16] | -0,12 [-0,33; 0,00] |
| eps_agregado | L-QEMU | 4 | 11.491,02 | 11.772,02 | 281,00 [240,53; 322,23] | 2,45 [2,09; 2,81] |
| eps_agregado | L-QEMU | 16 | 11.215,79 | 11.506,59 | 290,80 [266,93; 315,40] | 2,59 [2,38; 2,81] |
| eps_agregado | L-QEMU | 64 | 10.819,33 | 11.071,35 | 252,02 [182,59; 305,39] | 2,33 [1,68; 2,83] |
| cpu_total_media_pct | L-DVMM | 1 | 8,63 | 8,67 | 0,05 [-0,01; 0,09] | 0,54 [-0,07; 1,08] |
| cpu_total_media_pct | L-DVMM | 4 | 33,52 | 33,65 | 0,13 [0,07; 0,22] | 0,39 [0,21; 0,64] |
| cpu_total_media_pct | L-DVMM | 16 | 33,56 | 33,61 | 0,06 [0,00; 0,10] | 0,17 [0,01; 0,30] |
| cpu_total_media_pct | L-DVMM | 64 | 33,57 | 33,66 | 0,09 [0,04; 0,14] | 0,28 [0,13; 0,43] |
| cpu_total_media_pct | L-QEMU | 1 | 8,62 | 8,69 | 0,07 [0,02; 0,14] | 0,87 [0,22; 1,63] |
| cpu_total_media_pct | L-QEMU | 4 | 33,61 | 33,69 | 0,08 [0,02; 0,16] | 0,24 [0,05; 0,47] |
| cpu_total_media_pct | L-QEMU | 16 | 33,62 | 33,65 | 0,03 [-0,02; 0,07] | 0,09 [-0,05; 0,21] |
| cpu_total_media_pct | L-QEMU | 64 | 33,64 | 33,69 | 0,04 [-0,03; 0,11] | 0,13 [-0,08; 0,33] |
| ram_disp_media_delta_mib | L-DVMM | 1 | 19,95 | 16,24 | -3,71 [-28,76; 22,08] | n/a |
| ram_disp_media_delta_mib | L-DVMM | 4 | -29,99 | -8,74 | 21,25 [2,23; 40,13] | n/a |
| ram_disp_media_delta_mib | L-DVMM | 16 | -113,87 | -148,18 | -34,31 [-69,26; 2,54] | n/a |
| ram_disp_media_delta_mib | L-DVMM | 64 | -719,64 | -719,20 | 0,44 [-55,33; 58,34] | n/a |
| ram_disp_media_delta_mib | L-QEMU | 1 | -3,46 | -10,27 | -6,81 [-12,71; -0,92] | n/a |
| ram_disp_media_delta_mib | L-QEMU | 4 | -4,81 | -14,22 | -9,41 [-20,63; 0,31] | n/a |
| ram_disp_media_delta_mib | L-QEMU | 16 | -16,27 | -13,69 | 2,58 [-4,37; 10,34] | n/a |
| ram_disp_media_delta_mib | L-QEMU | 64 | -98,84 | -90,67 | 8,17 [-140,29; 167,67] | n/a |
| ram_disp_min_mib | L-DVMM | 1 | 7.150,21 | 6.924,25 | -225,96 [-348,60; -87,74] | -3,16 [-4,84; -1,23] |
| ram_disp_min_mib | L-DVMM | 4 | 7.199,49 | 6.860,92 | -338,57 [-417,53; -258,40] | -4,70 [-5,77; -3,60] |
| ram_disp_min_mib | L-DVMM | 16 | 7.031,58 | 6.766,74 | -264,84 [-342,51; -188,38] | -3,77 [-4,84; -2,69] |
| ram_disp_min_mib | L-DVMM | 64 | 6.554,15 | 6.261,67 | -292,47 [-416,79; -174,08] | -4,46 [-6,30; -2,67] |
| ram_disp_min_mib | L-QEMU | 1 | 6.838,28 | 6.916,20 | 77,92 [-33,56; 241,19] | 1,14 [-0,49; 3,53] |
| ram_disp_min_mib | L-QEMU | 4 | 6.850,88 | 6.898,50 | 47,62 [-59,08; 204,59] | 0,70 [-0,86; 2,99] |
| ram_disp_min_mib | L-QEMU | 16 | 6.837,18 | 6.846,96 | 9,78 [-45,22; 66,33] | 0,14 [-0,66; 0,97] |
| ram_disp_min_mib | L-QEMU | 64 | 6.819,78 | 6.830,33 | 10,54 [-49,47; 71,48] | 0,15 [-0,72; 1,05] |

## E4. EPS agregado: L-DVMM − L-QEMU por estimativa de sessão — Exploratória (não pré-registrada)

ABBA = média(S1, S4) − média(S2, S3); pares = posições vizinhas. IC 95% bootstrap reamostrando rodadas dentro de cada sessão. Última coluna: as 4 médias de sessão como observações (gl = 2).

| N | ABBA [IC] | ABBA % [IC] | S1 − S2 [IC] | S4 − S3 [IC] | Sessão como unidade [IC t, gl 2] | Idem, % |
|---|---|---|---|---|---|---|
| 1 | 1,6 [-1,7; 5,5] | 0,05 [-0,05; 0,17] | -1,4 [-6,0; 1,5] | 4,6 [0,5; 11,4] | 1,6 [-8,1; 11,2] | 0,05 [-0,25; 0,35] |
| 4 | 76,5 [53,0; 100,3] | 0,66 [0,46; 0,86] | 110,3 [88,5; 131,0] | 42,8 [0,9; 86,0] | 76,5 [-682,7; 835,7] | 0,66 [-5,87; 7,19] |
| 16 | 95,3 [76,4; 113,8] | 0,84 [0,67; 1,00] | 104,3 [87,5; 121,1] | 86,2 [53,1; 119,4] | 95,3 [-762,4; 952,9] | 0,84 [-6,71; 8,39] |
| 64 | 85,2 [47,5; 120,4] | 0,78 [0,43; 1,10] | 89,4 [19,4; 149,8] | 81,0 [46,5; 114,2] | 85,2 [-668,8; 839,3] | 0,78 [-6,11; 7,67] |

## E4. CPU total do host, média na janela: L-DVMM − L-QEMU por estimativa de sessão — Exploratória (não pré-registrada)

ABBA = média(S1, S4) − média(S2, S3); pares = posições vizinhas. IC 95% bootstrap reamostrando rodadas dentro de cada sessão. Última coluna: as 4 médias de sessão como observações (gl = 2).

| N | ABBA [IC] | ABBA % [IC] | S1 − S2 [IC] | S4 − S3 [IC] | Sessão como unidade [IC t, gl 2] | Idem, % |
|---|---|---|---|---|---|---|
| 1 | -0,01 [-0,05; 0,03] | -0,09 [-0,56; 0,36] | 0,01 [-0,04; 0,06] | -0,02 [-0,09; 0,03] | -0,01 [-0,20; 0,18] | -0,09 [-2,28; 2,10] |
| 4 | -0,06 [-0,11; -0,00] | -0,17 [-0,32; -0,01] | -0,08 [-0,12; -0,05] | -0,03 [-0,13; 0,07] | -0,06 [-0,39; 0,27] | -0,17 [-1,15; 0,80] |
| 16 | -0,05 [-0,08; -0,01] | -0,14 [-0,23; -0,03] | -0,06 [-0,12; 0,00] | -0,03 [-0,06; -0,00] | -0,05 [-0,18; 0,09] | -0,14 [-0,55; 0,28] |
| 64 | -0,05 [-0,10; -0,01] | -0,15 [-0,29; -0,03] | -0,08 [-0,14; -0,02] | -0,03 [-0,09; 0,03] | -0,05 [-0,27; 0,17] | -0,15 [-0,81; 0,50] |

## E4. RAM disponível média: janela − baseline: L-DVMM − L-QEMU por estimativa de sessão — Exploratória (não pré-registrada)

ABBA = média(S1, S4) − média(S2, S3); pares = posições vizinhas. IC 95% bootstrap reamostrando rodadas dentro de cada sessão. Última coluna: as 4 médias de sessão como observações (gl = 2).

| N | ABBA [IC] | ABBA % [IC] | S1 − S2 [IC] | S4 − S3 [IC] | Sessão como unidade [IC t, gl 2] | Idem, % |
|---|---|---|---|---|---|---|
| 1 | 25,0 [12,2; 37,9] | n/a | 23,4 [9,1; 38,4] | 26,5 [5,9; 47,3] | 25,0 [8,3; 41,7] | n/a |
| 4 | -9,8 [-20,6; 1,2] | n/a | -25,2 [-42,4; -7,4] | 5,5 [-6,6; 18,7] | -9,8 [-59,8; 40,2] | n/a |
| 16 | -116,0 [-134,5; -97,7] | n/a | -97,6 [-124,4; -72,3] | -134,5 [-160,1; -107,2] | -116,0 [-190,1; -42,0] | n/a |
| 64 | -624,7 [-690,1; -538,6] | n/a | -620,8 [-710,1; -490,2] | -628,5 [-707,5; -514,5] | -624,7 [-642,3; -607,1] | n/a |

## E4. RAM disponível mínima na janela: L-DVMM − L-QEMU por estimativa de sessão — Exploratória (não pré-registrada)

ABBA = média(S1, S4) − média(S2, S3); pares = posições vizinhas. IC 95% bootstrap reamostrando rodadas dentro de cada sessão. Última coluna: as 4 médias de sessão como observações (gl = 2).

| N | ABBA [IC] | ABBA % [IC] | S1 − S2 [IC] | S4 − S3 [IC] | Sessão como unidade [IC t, gl 2] | Idem, % |
|---|---|---|---|---|---|---|
| 1 | 160,0 [59,0; 252,9] | 2,33 [0,85; 3,70] | 311,9 [235,2; 394,9] | 8,1 [-179,7; 172,8] | 160,0 [-354,2; 674,2] | 2,33 [-5,15; 9,80] |
| 4 | 155,5 [68,9; 224,8] | 2,26 [1,00; 3,29] | 348,6 [287,1; 409,9] | -37,6 [-198,1; 83,5] | 155,5 [-580,0; 891,1] | 2,26 [-8,44; 12,96] |
| 16 | 57,1 [10,0; 105,1] | 0,83 [0,15; 1,54] | 194,4 [128,1; 263,4] | -80,2 [-145,5; -14,1] | 57,1 [-513,1; 627,2] | 0,83 [-7,50; 9,17] |
| 64 | -417,1 [-480,8; -348,3] | -6,11 [-7,03; -5,11] | -265,6 [-347,9; -170,6] | -568,7 [-664,1; -465,3] | -417,1 [-1.046,8; 212,5] | -6,11 [-15,34; 3,11] |

## E5. Tendência do EPS agregado dentro da sessão — Exploratória (não pré-registrada)

Inclinação por mínimos quadrados contra as horas desde a 1ª rodada da sessão (IC 95% t, gl = n − 2), em % da média da sessão.

| Sessão | Backend | N | n | Média | %/hora [IC 95%] | EPS/rodada [IC 95%] |
|---|---|---|---|---|---|---|
| S1 | L-DVMM | 1 | 15 | 3.250,0 | -0,08 [-0,30; 0,13] | -0,10 [-0,35; 0,15] |
| S1 | L-DVMM | 4 | 15 | 11.601,3 | 0,06 [-0,08; 0,20] | 0,26 [-0,33; 0,84] |
| S1 | L-DVMM | 16 | 15 | 11.320,1 | -0,01 [-0,18; 0,17] | -0,02 [-0,73; 0,68] |
| S1 | L-DVMM | 64 | 15 | 10.908,8 | -0,40 [-0,95; 0,16] | -1,57 [-3,77; 0,63] |
| S2 | L-QEMU | 1 | 15 | 3.251,4 | -0,03 [-0,08; 0,01] | -0,04 [-0,09; 0,01] |
| S2 | L-QEMU | 4 | 15 | 11.491,0 | -0,27 [-0,53; 0,00] | -1,12 [-2,25; 0,00] |
| S2 | L-QEMU | 16 | 15 | 11.215,8 | -0,06 [-0,28; 0,16] | -0,25 [-1,17; 0,67] |
| S2 | L-QEMU | 64 | 15 | 10.819,3 | -0,76 [-1,56; 0,04] | -3,03 [-6,22; 0,16] |
| S3 | L-QEMU | 1 | 15 | 3.247,4 | 0,01 [-0,32; 0,34] | 0,01 [-0,38; 0,41] |
| S3 | L-QEMU | 4 | 15 | 11.772,0 | 0,08 [-0,47; 0,62] | 0,35 [-2,03; 2,72] |
| S3 | L-QEMU | 16 | 15 | 11.506,6 | 0,18 [-0,14; 0,50] | 0,76 [-0,60; 2,13] |
| S3 | L-QEMU | 64 | 15 | 11.071,3 | 0,36 [-0,07; 0,79] | 1,50 [-0,26; 3,26] |
| S4 | L-DVMM | 1 | 15 | 3.252,0 | -0,02 [-0,05; 0,01] | -0,02 [-0,06; 0,01] |
| S4 | L-DVMM | 4 | 15 | 11.814,8 | 0,29 [-0,06; 0,63] | 1,23 [-0,24; 2,70] |
| S4 | L-DVMM | 16 | 15 | 11.592,8 | -0,06 [-0,48; 0,36] | -0,24 [-2,01; 1,53] |
| S4 | L-DVMM | 64 | 15 | 11.152,4 | -0,13 [-0,44; 0,19] | -0,51 [-1,79; 0,77] |

## E6. RAM disponível na recuperação (delta vs. baseline da rodada, MiB) — Exploratória (não pré-registrada)

Final = média dos últimos 5 s da recuperação de 30 s. Última coluna: baseline da rodada seguinte − baseline desta rodada (a última rodada da sessão não tem seguinte).

| Sessão | Backend | N | n | Carga (média) | Recuperação (média) | Recuperação final: média [mín.; máx.] | Baseline seguinte − atual |
|---|---|---|---|---|---|---|---|
| S1 | L-DVMM | 1 | 15 | 20,0 | 62,0 | 71,9 [-8,1; 132,6] | 80,4 |
| S1 | L-DVMM | 4 | 15 | -30,0 | 14,1 | 20,6 [-38,1; 56,2] | 31,5 |
| S1 | L-DVMM | 16 | 15 | -113,9 | 3,4 | 26,2 [-85,2; 114,3] | 37,3 |
| S1 | L-DVMM | 64 | 15 | -719,6 | -281,0 | -243,2 [-616,8; -153,7] | -216,6 |
| S2 | L-QEMU | 1 | 15 | -3,5 | 10,8 | 11,2 [-0,6; 25,7] | 14,6 |
| S2 | L-QEMU | 4 | 15 | -4,8 | -0,1 | 3,9 [-17,9; 38,4] | 5,9 |
| S2 | L-QEMU | 16 | 15 | -16,3 | -20,6 | -7,5 [-24,4; 18,8] | -1,5 |
| S2 | L-QEMU | 64 | 15 | -98,8 | -129,2 | -104,0 [-887,4; -23,2] | -101,3 |
| S3 | L-QEMU | 1 | 15 | -10,3 | -2,3 | -1,6 [-36,0; 26,1] | 0,3 |
| S3 | L-QEMU | 4 | 15 | -14,2 | -0,6 | 3,0 [-67,6; 26,9] | 6,3 |
| S3 | L-QEMU | 16 | 15 | -13,7 | -13,0 | -0,3 [-26,2; 15,3] | 6,6 |
| S3 | L-QEMU | 64 | 15 | -90,7 | -117,8 | -96,5 [-814,5; -13,4] | -89,2 |
| S4 | L-DVMM | 1 | 15 | 16,2 | 49,2 | 55,4 [-37,0; 159,4] | 67,9 |
| S4 | L-DVMM | 4 | 15 | -8,7 | 52,8 | 62,0 [21,8; 131,4] | 77,5 |
| S4 | L-DVMM | 16 | 15 | -148,2 | -21,9 | -4,1 [-85,7; 108,6] | 13,9 |
| S4 | L-DVMM | 64 | 15 | -719,2 | -280,4 | -241,2 [-546,2; -121,1] | -216,2 |

## E4b. Degrau entre as metades da campanha: média(S3, S4) − média(S1, S2) — Exploratória (não pré-registrada)

Cada backend tem uma sessão em cada metade (ABBA), então o degrau não entra na diferença entre backends. IC 95% bootstrap reamostrando dentro de cada sessão.

| Métrica | N | Degrau [IC] | Degrau % [IC] |
|---|---|---|---|
| eps_agregado | 1 | -1,00 [-4,92; 2,29] | -0,03 [-0,15; 0,07] |
| eps_agregado | 4 | 247,25 [224,18; 271,51] | 2,14 [1,94; 2,35] |
| eps_agregado | 16 | 281,75 [263,10; 300,75] | 2,50 [2,33; 2,67] |
| eps_agregado | 64 | 247,81 [209,23; 280,79] | 2,28 [1,92; 2,59] |
| cpu_total_media_pct | 1 | 0,06 [0,02; 0,10] | 0,70 [0,26; 1,18] |
| cpu_total_media_pct | 4 | 0,11 [0,06; 0,16] | 0,31 [0,18; 0,48] |
| cpu_total_media_pct | 16 | 0,04 [0,01; 0,07] | 0,13 [0,02; 0,22] |
| cpu_total_media_pct | 64 | 0,07 [0,03; 0,11] | 0,20 [0,08; 0,33] |

## E6b. Carryover: delta de RAM (vs. baseline da rodada) pelo N da rodada anterior — Exploratória (não pré-registrada)

A 1ª rodada de cada sessão não tem anterior.

| Backend | N | N anterior | n | Delta da média (MiB) | Baseline da rodada (MiB) |
|---|---|---|---|---|---|
| L-DVMM | 1 | 4 | 10 | -11,5 | 7.052,1 |
| L-DVMM | 1 | 16 | 7 | 17,6 | 7.160,3 |
| L-DVMM | 1 | 64 | 12 | 49,1 | 6.891,8 |
| L-DVMM | 4 | 1 | 10 | -45,8 | 7.154,7 |
| L-DVMM | 4 | 4 | 1 | -49,9 | 7.299,5 |
| L-DVMM | 4 | 16 | 13 | -5,8 | 7.074,5 |
| L-DVMM | 4 | 64 | 6 | 0,5 | 6.835,1 |
| L-DVMM | 16 | 1 | 10 | -170,7 | 7.039,0 |
| L-DVMM | 16 | 4 | 7 | -160,4 | 7.073,6 |
| L-DVMM | 16 | 16 | 2 | -158,6 | 7.095,6 |
| L-DVMM | 16 | 64 | 11 | -71,2 | 7.020,4 |
| L-DVMM | 64 | 1 | 9 | -722,2 | 7.147,7 |
| L-DVMM | 64 | 4 | 12 | -720,4 | 7.177,0 |
| L-DVMM | 64 | 16 | 7 | -693,9 | 6.994,1 |
| L-DVMM | 64 | 64 | 1 | -599,2 | 7.119,6 |
| L-QEMU | 1 | 4 | 5 | -10,9 | 6.884,1 |
| L-QEMU | 1 | 16 | 12 | -7,7 | 6.849,5 |
| L-QEMU | 1 | 64 | 12 | -2,5 | 6.855,4 |
| L-QEMU | 4 | 1 | 12 | -18,9 | 6.956,8 |
| L-QEMU | 4 | 4 | 3 | -12,4 | 6.835,3 |
| L-QEMU | 4 | 16 | 7 | -3,2 | 6.865,2 |
| L-QEMU | 4 | 64 | 8 | 0,1 | 6.837,6 |
| L-QEMU | 16 | 1 | 11 | -17,7 | 6.848,9 |
| L-QEMU | 16 | 4 | 7 | -20,2 | 6.908,4 |
| L-QEMU | 16 | 16 | 4 | -16,2 | 6.876,5 |
| L-QEMU | 16 | 64 | 8 | -6,0 | 6.840,4 |
| L-QEMU | 64 | 1 | 7 | -47,8 | 6.885,2 |
| L-QEMU | 64 | 4 | 14 | -94,1 | 6.919,3 |
| L-QEMU | 64 | 16 | 7 | -42,3 | 6.892,1 |
| L-QEMU | 64 | 64 | 1 | -16,3 | 6.798,5 |

## E6c. RAM com o baseline de SESSÃO (60 s) — L-DVMM − L-QEMU — Exploratória (não pré-registrada)

Holm sobre os 4 N de cada métrica. Sem diferença relativa (referência perto de zero).

| Métrica | N | L-DVMM | L-QEMU | Diferença [IC 95%] | Welch p (Holm) |
|---|---|---|---|---|---|
| ram_disp_media_delta_sessao_mib | 1 | -827,2 | -1.046,8 | 219,6 [118,5; 310,5] | <0,001 |
| ram_disp_media_delta_sessao_mib | 4 | -838,8 | -1.051,1 | 212,3 [125,6; 283,1] | <0,001 |
| ram_disp_media_delta_sessao_mib | 16 | -967,2 | -1.083,9 | 116,6 [69,4; 164,4] | <0,001 |
| ram_disp_media_delta_sessao_mib | 64 | -1.448,0 | -1.094,3 | -353,7 [-414,1; -285,9] | <0,001 |
| ram_disp_min_delta_sessao_mib | 1 | -816,7 | -1.032,4 | 215,7 [114,3; 309,7] | <0,001 |
| ram_disp_min_delta_sessao_mib | 4 | -823,8 | -1.035,0 | 211,2 [120,4; 282,0] | <0,001 |
| ram_disp_min_delta_sessao_mib | 16 | -954,8 | -1.067,6 | 112,8 [66,3; 159,9] | <0,001 |
| ram_disp_min_delta_sessao_mib | 64 | -1.446,1 | -1.084,6 | -361,4 [-426,1; -292,9] | <0,001 |

## E6d. RAM: mudança de N = 1 para N = 64 dentro de cada backend (MiB) — Exploratória (não pré-registrada)

IC 95% bootstrap (reamostra rodadas em cada N).

| Medida | Backend | N = 1 | N = 64 | Mudança [IC 95%] |
|---|---|---|---|---|
| RAM disponível mínima absoluta (primária) | L-DVMM | 7.037,2 | 6.407,9 | -629,3 [-741,3; -516,7] |
| RAM disponível mínima absoluta (primária) | L-QEMU | 6.877,2 | 6.825,1 | -52,2 [-142,7; 14,9] |
| Delta da média vs. baseline da rodada (primária) | L-DVMM | 18,1 | -719,4 | -737,5 [-769,7; -708,0] |
| Delta da média vs. baseline da rodada (primária) | L-QEMU | -6,9 | -94,8 | -87,9 [-167,6; -32,9] |
| Delta da média vs. baseline de sessão | L-DVMM | -827,2 | -1.448,0 | -620,8 [-709,4; -537,4] |
| Delta da média vs. baseline de sessão | L-QEMU | -1.046,8 | -1.094,3 | -47,5 [-134,2; 17,5] |
| Delta da mínima vs. mínima do baseline de sessão | L-DVMM | -816,7 | -1.446,1 | -629,3 [-723,3; -542,8] |
| Delta da mínima vs. mínima do baseline de sessão | L-QEMU | -1.032,4 | -1.084,6 | -52,2 [-136,4; 13,9] |

## E8. RQ4: variação do EPS agregado a partir de N = 4 — Exploratória (não pré-registrada)

Razão de médias com IC 95% bootstrap (reamostra rodadas em cada N). A razão e a eficiência em relação ao N = 1 são primárias (`rq4_tendencia_N.csv`).

| Backend | De N | Para N | Razão [IC] | Variação % [IC] |
|---|---|---|---|---|
| L-DVMM | 4 | 16 | 0,9785 [0,9731; 0,9841] | -2,15 [-2,69; -1,59] |
| L-QEMU | 4 | 16 | 0,9768 [0,9704; 0,9833] | -2,32 [-2,96; -1,67] |
| L-DVMM − L-QEMU (p.p.) | 4 | 16 | — | 0,18 [-0,67; 1,01] |
| L-DVMM | 4 | 64 | 0,9421 [0,9369; 0,9474] | -5,79 [-6,31; -5,26] |
| L-QEMU | 4 | 64 | 0,9410 [0,9345; 0,9473] | -5,90 [-6,55; -5,27] |
| L-DVMM − L-QEMU (p.p.) | 4 | 64 | — | 0,11 [-0,69; 0,94] |

## E7. Modelo misto — Exploratória (não pré-registrada)

statsmodels NÃO está instalado; o modelo misto não foi ajustado (não instalado de propósito). A coluna "sessão como unidade" da E4 é a alternativa simples.
