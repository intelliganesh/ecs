"""Audit delivery acknowledgement journal; no SQL/SP replacement.

Keep the unchanged SP's global pending-batch semantics. Changed pending groups
or uncertain SMTP submissions need review rather than automatic duplicate sends.
"""
from collections import Counter
import hashlib
import json

from app.scheduler_state import state_root, read_state, write_state


class AuditDelivery:
    def __init__(self, settings, before, notices):
        self.settings = settings
        self.groups = {}
        self.entries = []
        previous_keys = {}
        sent_history = {}
        occurrences = Counter()
        for notice in notices:
            audit = notice['auditId']
            if audit not in self.groups:
                ids = sorted(key for key, (master, flag) in before.items() if master == audit and flag == 'N')
                path = state_root(settings) / 'audit-delivery' / f'{audit}.json'
                state = read_state(path)
                if state and state['pendingIds'] != ids:
                    if all(before.get(key, (None, None))[1] in {'Y','D'} for key in state['pendingIds']):
                        state = None
                    else:
                        state['blocked'] = True
                if state is None:
                    state = {'pendingIds': ids, 'messages': {}, 'blocked': False}
                previous_keys[audit] = set(state['messages'])
                sent_history[audit] = any(item['status'] in {'accepted', 'sending', 'uncertain'} for item in state['messages'].values())
                self.groups[audit] = (path, state)
            signature = hashlib.sha256(json.dumps(notice, sort_keys=True).encode()).hexdigest()
            occurrences[(audit, signature)] += 1
            key = f'{signature}:{occurrences[(audit, signature)]}'
            path, state = self.groups[audit]
            item = state['messages'].setdefault(key, {'status': 'pending', 'attempts': 0})
            if item['status'] == 'sending':
                item['status'] = 'uncertain'
            self.entries.append((audit, key))
        for audit, (path, state) in self.groups.items():
            current_keys = {key for master, key in self.entries if master == audit}
            if sent_history[audit] and previous_keys[audit] != current_keys:
                state['blocked'] = True  # Templates/recipients changed after possible delivery.
            write_state(path, state)

    def item(self, index):
        audit, key = self.entries[index]
        return self.groups[audit][1]['messages'][key]

    def status(self, index):
        audit, _ = self.entries[index]
        if self.groups[audit][1]['blocked']:
            return 'uncertain'
        item = self.item(index)
        if item['attempts'] >= self.settings.scheduler_mail_max_attempts and item['status'] != 'accepted':
            return 'exhausted'
        return item['status']

    def set(self, index, status):
        audit, _ = self.entries[index]
        path, state = self.groups[audit]
        item = self.item(index)
        item['status'] = status
        if status == 'sending':
            item['attempts'] += 1
        write_state(path, state)
