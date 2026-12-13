-- 003: nombres de The Odds API -> nombres de football-data.co.uk (los que usa el modelo propio).
-- Si el log del motor dice "equipo sin histórico", agrega aquí la fila que falte.
INSERT INTO team_aliases (alias, canonical) VALUES
  -- Premier League
  ('Brighton and Hove Albion', 'Brighton'), ('Coventry City', 'Coventry'), ('Hull City', 'Hull'),
  ('Ipswich Town', 'Ipswich'), ('Leeds United', 'Leeds'), ('Manchester City', 'Man City'),
  ('Manchester United', 'Man United'), ('Newcastle United', 'Newcastle'),
  ('Nottingham Forest', 'Nott''m Forest'), ('Tottenham Hotspur', 'Tottenham'),
  ('West Ham United', 'West Ham'), ('Wolverhampton Wanderers', 'Wolves'),
  ('Leicester City', 'Leicester'), ('Sheffield United', 'Sheffield United'),
  -- LaLiga
  ('Alavés', 'Alaves'), ('Athletic Bilbao', 'Ath Bilbao'), ('Atlético Madrid', 'Ath Madrid'),
  ('CA Osasuna', 'Osasuna'), ('Celta Vigo', 'Celta'), ('Deportivo La Coruña', 'La Coruna'),
  ('Elche CF', 'Elche'), ('Espanyol', 'Espanol'), ('Málaga', 'Malaga'), ('Rayo Vallecano', 'Vallecano'),
  ('Real Betis', 'Betis'), ('Real Racing Club de Santander', 'Santander'), ('Real Sociedad', 'Sociedad'),
  ('Real Oviedo', 'Oviedo'), ('RCD Mallorca', 'Mallorca'), ('Girona FC', 'Girona'),
  -- Liga MX
  ('Guadalajara', 'Guadalajara Chivas'), ('Club América', 'Club America'), ('América', 'Club America'),
  ('Tigres', 'Tigres UANL'), ('Pumas UNAM', 'UNAM Pumas'), ('Pumas', 'UNAM Pumas'),
  ('Tijuana', 'Club Tijuana'), ('León', 'Club Leon'), ('Club León', 'Club Leon'),
  ('Atlético San Luis', 'Atl. San Luis'), ('Atletico San Luis', 'Atl. San Luis'),
  ('FC Juárez', 'Juarez'), ('Juárez', 'Juarez'), ('Mazatlán FC', 'Mazatlan FC'),
  ('Querétaro', 'Queretaro'), ('Querétaro FC', 'Queretaro'), ('CF Monterrey', 'Monterrey'),
  ('CF Pachuca', 'Pachuca'), ('Club Necaxa', 'Necaxa'), ('Club Puebla', 'Puebla'),
  ('Deportivo Toluca', 'Toluca'), ('Atlas FC', 'Atlas'), ('Club Santos Laguna', 'Santos Laguna')
ON CONFLICT (alias) DO NOTHING;
