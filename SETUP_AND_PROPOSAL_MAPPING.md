# Setup + Proposal Mapping

## Setup order
1. **Supabase**: run `backend/app/db_migrations/001_ai_blockchain_tables.sql` in the SQL editor.
2. **Models**: download the trained `.pkl`/`.keras` files from the 3 Kaggle notebooks into `backend/app/ml_models/` (names in that folder's README).
3. **Backend**: `cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload`
4. **Blockchain**: follow `blockchain/README.md` (Hardhat, Sepolia), then set `BLOCKCHAIN_RPC_URL` / `BLOCKCHAIN_PRIVATE_KEY` in `backend/.env`.
5. **Frontend**: `cd frontend && npm install && npm run dev` (installs Material-UI).

## Proposal -> implementation
| Proposal item | Where |
|---|---|
| Emission Prediction (RF/XGBoost/LSTM) | notebook 1, `services/ml_service.py`, `POST /emissions/predict` |
| Fraud / Anomaly (Isolation Forest/Autoencoder) | notebook 2, `POST /emissions/fraud-check` |
| Human Behavior & Risk Scoring (XGBoost/RF + SHAP) | notebook 3, `POST /emissions/risk-score` |
| Bands 0-30 / 31-50 / 51-70 / 71-100 | `ml_service._band_for_score`, `credit_service.apply_risk_outcome` |
| Reward credits + NFT certificate | `CarbonCreditManager.rewardExcellent`, `ExcellenceCertificate.sol` |
| Grace period + auto penalty (smart contract) | `startGrace` / `resolveGrace` |
| Immediate penalty (burn) | `penalizeCritical` |
| Tokenized credits (ERC-20), testnet | `CarbonCreditToken.sol`, Hardhat Sepolia |
| Marketplace buy/sell | `routes/credits.py` `/credits/market`, Credits page |
| Challenges | Alert band -> `challenges` table |
| Report generation (PDF) | `services/report_service.py`, `GET /reports/{monthly|yearly}` |
| Chatbot (from DB data, no external access) | `services/chatbot_service.py`, `POST /chatbot/ask` |
| React + Material-UI, wallet (MetaMask) | new pages use MUI; MetaMask connect on Credits page |

## Not verified here (no network / no model files / no wallet)
Full app run, `npm install`/build, contract compile/deploy, and live model inference were not executable in my environment. Verified: all Python compiles, PDF generation and chatbot tested with sample data.
