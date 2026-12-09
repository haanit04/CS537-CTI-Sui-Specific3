CS 537 Specific 3 baseline analysis
24 rounds; 9,660 successful unique transactions; exact integer-MIST summary reconciliation.
Models use first three and remaining seven accesses in each n=10 pilot: G(n)=3*Gf+(n-3)*Gr. Predictions are estimates, not measurements. Gross storage and rebates grow with record size; linear approximation is workload-specific. Links are recorded transaction URLs, not independently queried; first/last are representative only, full evidence in transaction_evidence.csv. Supplementary n>1000 workload remains pending and is excluded.
Run from project root: python frontend/analyze_results.py
Dependencies: pandas numpy matplotlib
