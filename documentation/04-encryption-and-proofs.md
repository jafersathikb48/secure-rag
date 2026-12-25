# Encryption and proofs

## Encryption

`crypto/encryption.py` uses AES-256-GCM from the `cryptography` package. Each chunk gets a random 96-bit nonce. GCM adds a 16-byte tag, so any change to the ciphertext or nonce makes decryption fail. The ciphertext and nonce are stored as Base64.

The tag alone doesn't show that a chunk is in the right place. A copied chunk from another position still decrypts. The proofs cover that.

## Hashes

`crypto/hashing.py` puts a different first byte in front of each kind of input, so a leaf can't be passed off as an inner node.

| Prefix | Input |
|---|---|
| `0x00` | Leaf: organization, user, document, chunk ID, chunk number and the hash of the text |
| `0x01` | Inner node: left and right hashes |
| `0x03` | User root: user, chunk count and the combined peaks |
| `0x04` | Organization root: organization, user count, chunk count and the combined peaks |

## Merkle Mountain Ranges

A range is a row of perfect binary trees. With 11 leaves there are three, holding 8, 2 and 1 leaves. The peaks are combined from right to left into one hash. A proof lists the sibling hashes up to the peak, plus the other peaks, so it grows with the logarithm of the number of chunks.

There are two levels. `mmr/user_mmr.py` covers the chunks of one user, and `mmr/cloud_mmr.py` covers the user roots of the organization. `verify_two_tier_proof()` in `mmr/proof.py` walks from the chunk to the organization root.

The root is stored in Qdrant too, but the app never compares against that copy. A changed chunk with a freshly built, valid proof is refused, because its root isn't the saved one.
