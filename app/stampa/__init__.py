"""Modulo di stampa etichette (RIFIN 84): dal verbale di produzione al
nastro della stampante, dentro il registro-lotti.

Quattro pezzi, ognuno col suo lavoro, nessun legame con il resto
dell'app così domani il modulo si può estrarre come servizio separato:
- template.py: EtichettaIngredienti, il disegno Pillow (regole di progetto:
  niente quantità, allergeni in MAIUSCOLO GRASSETTO, lotto nel footer,
  altezza dinamica);
- adapters.py: un adapter per MARCA (Brother QL-700 via brother_ql,
  Dymo LabelWriter 450 via coda di stampa) + ADATTATORI, il registro;
- config.py: la lettura di config/stampanti.toml (file LOCALE: nel repo
  c'è solo stampanti.example.toml da copiare e adattare);
- api.py: il router /api/stampa (stampanti, anteprima PNG, stampa reale).
"""
