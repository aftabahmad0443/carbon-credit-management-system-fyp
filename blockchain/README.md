# Blockchain (Ethereum testnet, Solidity, Hardhat)
1. `cd blockchain && npm install`
2. Copy `.env.example` to `.env`, fill Sepolia RPC URL + a TESTNET-only private key.
3. `npx hardhat compile` then `npm run deploy:sepolia` (or start `npx hardhat node` and `deploy:local`).
4. Deploy writes ABI + addresses to `backend/app/blockchain_artifacts/`; the backend reads them automatically.
5. Put the same key in backend `.env` as `BLOCKCHAIN_PRIVATE_KEY` and the RPC in `BLOCKCHAIN_RPC_URL`.
Never use a real-funds key.
