const hre = require("hardhat");
const fs = require("fs");
const path = require("path");

async function main() {
  const Token = await hre.ethers.getContractFactory("CarbonCreditToken");
  const token = await Token.deploy(); await token.waitForDeployment();
  const Cert = await hre.ethers.getContractFactory("ExcellenceCertificate");
  const cert = await Cert.deploy(); await cert.waitForDeployment();
  const Mgr = await hre.ethers.getContractFactory("CarbonCreditManager");
  const mgr = await Mgr.deploy(await token.getAddress(), await cert.getAddress());
  await mgr.waitForDeployment();

  // Manager must own token + certificate contracts so it can mint/burn.
  await (await token.transferOwnership(await mgr.getAddress())).wait();
  await (await cert.transferOwnership(await mgr.getAddress())).wait();

  const out = {
    token: await token.getAddress(),
    certificate: await cert.getAddress(),
    manager: await mgr.getAddress(),
    network: hre.network.name,
    chainId: (await hre.ethers.provider.getNetwork()).chainId.toString(),
    deployedAt: new Date().toISOString(),
  };
  console.log(out);

  // Export ABI + addresses for the backend.
  const dest = path.join(__dirname, "..", "..", "backend", "app", "blockchain_artifacts");
  fs.mkdirSync(dest, { recursive: true });
  fs.writeFileSync(path.join(dest, "addresses.json"), JSON.stringify(out, null, 2));
  for (const n of ["CarbonCreditToken", "ExcellenceCertificate", "CarbonCreditManager"]) {
    const a = await hre.artifacts.readArtifact(n);
    fs.writeFileSync(path.join(dest, n + ".abi.json"), JSON.stringify(a.abi, null, 2));
  }
}
main().catch((e) => { console.error(e); process.exit(1); });
