// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/token/ERC721/extensions/ERC721URIStorage.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title ExcellenceCertificate - NFT digital certificate for low-risk (Excellent) organizations
contract ExcellenceCertificate is ERC721URIStorage, Ownable {
    uint256 public nextTokenId = 1;

    constructor() ERC721("Excellence Certificate", "CCERT") Ownable(msg.sender) {}

    function mintCertificate(address to, string calldata uri) external onlyOwner returns (uint256) {
        uint256 id = nextTokenId++;
        _safeMint(to, id);
        _setTokenURI(id, uri);
        return id;
    }
}
