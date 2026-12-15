"""Synthetic transport. The holder of a packet can forward its existing stamp."""

from hashlib import sha256
from random import Random

from network import Trace
from provenance import Envelope, Stamp


class StampChannel(Trace):
    def __init__(self, namespace: str, chance: float):
        super().__init__()
        if not 0 <= chance <= 1:
            raise ValueError("disclosure probability out of bounds")
        self.namespace = namespace
        self.chance = chance
        self._carried: dict[str, Stamp] = {}

    def publish(self, uid, speaker, claim):
        super().publish(uid, speaker, claim)
        # One series per originator and question in this laboratory. A later
        # publication in this series can supersede an earlier one when delivered.
        q = claim.question
        label = f"{self.namespace}/{speaker}/{q.shop}/{q.start}/{q.end}"
        self._carried[uid] = Stamp.issue(sha256(label.encode()).hexdigest()[:24], claim)

    def send(self, parent, uid, speaker, to, at, state, *, available=True,
             attribution="quoted"):
        sent = super().send(parent, uid, speaker, to, at, state, available=available,
                            attribution=attribution)
        if not sent:
            return False
        already_in_packet = self._carried.get(parent)
        consent = Random(f"attest/{self.namespace}/{uid}").random() < self.chance
        if already_in_packet and consent and already_in_packet.binds(self.nodes[uid].claim):
            self._carried[uid] = already_in_packet
        return True

    def envelopes(self, readers, end):
        return {uid: tuple(Envelope(r, self._carried.get(r.uid)) for r in received)
                for uid, received in self.reads(readers, end).items()}
