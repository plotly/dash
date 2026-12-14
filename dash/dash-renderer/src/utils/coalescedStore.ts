import {Store} from 'redux';

export type CoalescedStore<S> = Store<S> & {flush: () => void};

// React only needs the state a burst of dispatches ends with. Notifying it on
// each one re-runs every mounted component's selector every time.
export function coalescedStore<S>(store: Store<S>): CoalescedStore<S> {
    const listeners = new Set<() => void>();
    let scheduled = false;
    const flush = () => {
        if (!scheduled) {
            return;
        }
        scheduled = false;
        listeners.forEach(listener => listener());
    };
    store.subscribe(() => {
        if (scheduled) {
            return;
        }
        scheduled = true;
        queueMicrotask(flush);
    });
    return {
        ...store,
        flush,
        subscribe: listener => {
            listeners.add(listener);
            return () => listeners.delete(listener);
        }
    };
}
