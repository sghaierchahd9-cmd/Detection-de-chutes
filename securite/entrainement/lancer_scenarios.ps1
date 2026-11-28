$duree = 1800
$scenarios = @(
  @{ nom = "3ch";        args = "--chambres 12,13,14 --chutes-par-heure 3" },
  @{ nom = "8ch_actif";  args = "--chambres 12,13,14,15,16,17,18,19 --chutes-par-heure 6" },
  @{ nom = "sans_fond";  args = "--chambres 12,13 --sans-fond --chutes-par-heure 2" }
)

foreach ($s in $scenarios) {
  Write-Host "=== Scénario $($s.nom) ==="
  $flotte = Start-Process python -PassThru -NoNewWindow `
    -ArgumentList "simulateurs\flotte.py $($s.args) --duree $duree"
  Start-Sleep -Seconds 3
  python entrainement\enregistreur.py --duree ($duree - 10) `
    --sortie "donnees\normal_$($s.nom).csv"
  $flotte.WaitForExit()
  Start-Sleep -Seconds 10
}

Write-Host "=== Terminé : 4 scénarios enregistrés ==="