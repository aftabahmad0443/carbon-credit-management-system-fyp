// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/// @title CarbonCreditToken - ERC20 carbon credit (1 token = 1 credit)
/// @dev Only the owner (the CarbonCreditManager) may mint or burn.
contract CarbonCreditToken is ERC20, Ownable {
    constructor() ERC20("Carbon Credit", "CCR") Ownable(msg.sender) {}

    function mint(address to, uint256 amount) external onlyOwner {
        _mint(to, amount);
    }

    function burnFrom(address from, uint256 amount) external onlyOwner {
        _burn(from, amount);
    }

    /// Move credits held by `from` to `to`. Only the manager may call this, and
    /// only for a marketplace settlement after the seller approved the manager
    /// as a spender (checked in CarbonCreditManager.buyCredits).
    function transferFromManager(address from, address to, uint256 amount) external onlyOwner {
        _transfer(from, to, amount);
    }
}
