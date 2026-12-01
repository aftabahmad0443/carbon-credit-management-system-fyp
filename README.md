# AI-Powered Blockchain-Based Carbon Credit Management System

Final-Year Project (FYP) — Department of Computer Science, COMSATS University Islamabad (Attock Campus).

- **AI Layer:** Emission Prediction (Random Forest / XGBoost), Fraud & Anomaly + Double-Counting Detection (Isolation Forest + duplicate claim verification), and Human Behavior Change & Emission Risk Scoring (XGBoost + TreeSHAP explainability).
- **Blockchain Layer:** Solidity Smart Contracts (`CarbonCreditToken` ERC-20, `ExcellenceCertificate` ERC-721 NFT, `CarbonCreditManager`) deployed on Ethereum Testnet (Sepolia / local Hardhat).
- **Off-Chain Data Store:** PostgreSQL / Supabase (with local SQLite fallback for isolated testing).
- **Orchestration Backend:** FastAPI (Python) exposing REST endpoints for AI models, credit lifecycle, PDF reports, and context-aware NLP chatbot.
- **Frontend Dashboard:** React + Vite + Material-UI dashboard.

---

## 1. Repository Layout

```text
FYP/
├── backend/                    # FastAPI backend + AI/Blockchain orchestration
│   ├── app/
│   │   ├── main.py             # Application entry point, middleware, routers
│   │   ├── dependencies.py     # Authentication & authorization dependencies
│   │   ├── core/               # Config, security, errors, logging, middleware
│   │   ├── routes/             # health, auth, users, emissions, credits, reports, chatbot
│   │   ├── schemas/            # Pydantic request/response models
│   │   ├── services/           # AI services (prediction, fraud, risk+SHAP), credit engine, Web3 bridge, PDF reports, NLP chatbot
│   │   ├── ml_models/          # Trained model artifacts (.pkl)
│   │   └── blockchain_artifacts/ # Contract ABIs & deployed addresses.json
│   ├── tests/                  # Automated pytest suite
│   ├── requirements.txt
│   └── .env.example
├── frontend/                   # React + Vite + Material-UI dashboard
│   └── src/
│       ├── services/api.js     # Unified backend API client
│       ├── context/            # AuthContext
│       ├── components/         # Layout, ProtectedRoute
│       └── pages/              # Login, Register, Dashboard, Emissions, Credits, Reports, Chatbot, Profile
├── blockchain/                 # Hardhat + Solidity smart contracts
│   ├── contracts/              # CarbonCreditToken.sol, ExcellenceCertificate.sol, CarbonCreditManager.sol
│   ├── scripts/deploy.js       # Deployment script (localhost & Sepolia testnet)
│   └── hardhat.config.js
└── ai/                         # Datasets, preprocessing, training scripts & evaluation notebooks