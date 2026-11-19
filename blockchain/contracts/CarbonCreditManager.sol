// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/Ownable.sol";
import "./CarbonCreditToken.sol";
import "./ExcellenceCertificate.sol";

/// @title CarbonCreditManager - reward / grace-period / penalty logic driven by the AI risk score
/// @dev Also owns the on-chain marketplace and credit retirement. The owner is
/// the backend issuer wallet and is the only address that may mint/burn.
/// Bands (proposal): 0-30 Excellent, 31-50 Alert, 51-70 Dangerous (grace), 71-100 Critical.
contract CarbonCreditManager is Ownable {
    CarbonCreditToken public token;
    ExcellenceCertificate public certificate;

    struct Grace { uint256 deadline; uint256 penalty; bool active; }
    mapping(address => Grace) public graces;

    struct Listing { address seller; uint256 amount; uint256 pricePerCredit; bool open; }
    mapping(uint256 => Listing) public listings;
    uint256 public nextListingId = 1;

    /// Credits permanently retired (offset) by an address.
    mapping(address => uint256) public retiredCredits;
    uint256 public totalRetired;

    event Rewarded(address indexed org, uint256 amount, uint256 certificateId);
    event GraceStarted(address indexed org, uint256 deadline, uint256 penalty);
    event GraceCancelled(address indexed org);
    event Penalized(address indexed org, uint256 amount, bool automatic);
    event CreditsIssued(address indexed to, uint256 amount, string recordRef);
    event Listed(uint256 indexed listingId, address indexed seller, uint256 amount, uint256 pricePerCredit);
    event ListingCancelled(uint256 indexed listingId);
    event Purchased(uint256 indexed listingId, address indexed buyer, address indexed seller, uint256 amount, uint256 pricePaid);
    event Retired(address indexed org, uint256 amount, string reason);
    event Transferred(address indexed from, address indexed to, uint256 amount);

    constructor(address tokenAddr, address certAddr) Ownable(msg.sender) {
        token = CarbonCreditToken(tokenAddr);
        certificate = ExcellenceCertificate(certAddr);
    }

    /// Excellent band: bonus credits + NFT certificate.
    function rewardExcellent(address org, uint256 amount, string calldata certURI) external onlyOwner {
        token.mint(org, amount);
        uint256 id = certificate.mintCertificate(org, certURI);
        emit Rewarded(org, amount, id);
    }

    /// Controlled issuance for an eligible (Excellent band) verified record.
    /// `recordRef` links the on-chain mint to the off-chain application record.
    function mintCredits(address to, uint256 amount, string calldata recordRef) external onlyOwner {
        token.mint(to, amount);
        emit CreditsIssued(to, amount, recordRef);
    }

    /// Dangerous band: start grace period; penalty enforced automatically if not improved.
    function startGrace(address org, uint256 graceDays, uint256 penalty) external onlyOwner {
        graces[org] = Grace(block.timestamp + graceDays * 1 days, penalty, true);
        emit GraceStarted(org, block.timestamp + graceDays * 1 days, penalty);
    }

    /// Called with the latest AI outcome: improved => cancel, else enforce after deadline.
    function resolveGrace(address org, bool improved) external onlyOwner {
        Grace storage g = graces[org];
        require(g.active, "no active grace");
        if (improved) {
            g.active = false;
            emit GraceCancelled(org);
        } else {
            require(block.timestamp >= g.deadline, "grace period not over");
            g.active = false;
            _burn(org, g.penalty, true);
        }
    }

    /// Critical band: immediate penalty (credits burned).
    function penalizeCritical(address org, uint256 amount) external onlyOwner {
        _burn(org, amount, false);
    }

    // ---- Marketplace ------------------------------------------------------

    /// Seller approves this contract, then lists credits for sale.
    function createListing(uint256 amount, uint256 pricePerCredit) external returns (uint256) {
        require(amount > 0, "amount must be > 0");
        require(token.balanceOf(msg.sender) >= amount, "insufficient balance");
        require(token.allowance(msg.sender, address(this)) >= amount, "approve the manager before listing");
        uint256 id = nextListingId++;
        listings[id] = Listing(msg.sender, amount, pricePerCredit, true);
        emit Listed(id, msg.sender, amount, pricePerCredit);
        return id;
    }

    function cancelListing(uint256 listingId) external {
        Listing storage l = listings[listingId];
        require(l.open, "listing not open");
        require(l.seller == msg.sender || msg.sender == owner(), "not your listing");
        l.open = false;
        emit ListingCancelled(listingId);
    }

    /// Buyer pays the seller directly; the manager moves the credits.
    /// `pricePerCredit` is the price of ONE whole credit (1e18 wei units), so
    /// total cost = amount * pricePerCredit / 1e18.
    function buyCredits(uint256 listingId) external payable {
        Listing storage l = listings[listingId];
        require(l.open, "listing not open");
        require(l.seller != msg.sender, "cannot buy own listing");
        uint256 total = (l.amount * l.pricePerCredit) / 1e18;
        require(msg.value >= total, "insufficient payment");
        l.open = false;
        token.transferFromManager(l.seller, msg.sender, l.amount);
        (bool paid, ) = l.seller.call{value: total}("");
        require(paid, "seller payment failed");
        if (msg.value > total) {
            (bool refunded, ) = msg.sender.call{value: msg.value - total}("");
            require(refunded, "refund failed");
        }
        emit Purchased(listingId, msg.sender, l.seller, l.amount, total);
    }

    /// Direct peer-to-peer credit transfer (no payment).
    function transferCredits(address to, uint256 amount) external {
        _transferCredits(msg.sender, to, amount);
    }

    /// Owner-driven transfer for a holder who cannot sign locally (prototype:
    /// the backend issuer wallet submits on the user's behalf).
    function transferFor(address from, address to, uint256 amount) external onlyOwner {
        _transferCredits(from, to, amount);
    }

    function _transferCredits(address from, address to, uint256 amount) internal {
        require(to != address(0), "invalid recipient");
        require(token.balanceOf(from) >= amount, "insufficient balance");
        token.transferFromManager(from, to, amount);
        emit Transferred(from, to, amount);
    }

    // ---- Retirement / offsetting -----------------------------------------

    /// Permanently retire credits: burned and recorded, cannot be re-used.
    function retireCredits(uint256 amount, string calldata reason) external {
        _retire(msg.sender, amount, reason);
    }

    /// Owner-driven retirement for a holder who cannot sign locally (prototype:
    /// the backend issuer wallet submits on the user's behalf). The holder's
    /// balance is what is burned, never the owner's.
    function retireFor(address holder, uint256 amount, string calldata reason) external onlyOwner {
        _retire(holder, amount, reason);
    }

    function _retire(address holder, uint256 amount, string calldata reason) internal {
        require(amount > 0, "amount must be > 0");
        require(token.balanceOf(holder) >= amount, "insufficient balance");
        token.burnFrom(holder, amount);
        retiredCredits[holder] += amount;
        totalRetired += amount;
        emit Retired(holder, amount, reason);
    }

    function _burn(address org, uint256 amount, bool automatic) internal {
        uint256 bal = token.balanceOf(org);
        uint256 burnAmt = amount > bal ? bal : amount;
        token.burnFrom(org, burnAmt);
        emit Penalized(org, burnAmt, automatic);
    }
}
