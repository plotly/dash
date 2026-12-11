import {Store} from 'redux';

// React only needs the state a burst of dispatches ends with. Notifying it on
// each one re-runs every mounted component's selector every time.
export function coalescedStore<S>(store: Store<S>): Store<S> {
    const listeners = new Set<() => void>();
    let scheduled = false;
    store.subscribe(() => {
        if (scheduled) {
            return;
        }
        scheduled = true;
        queueMicrotask(() => {
            scheduled = false;
            listeners.forEach(listener => listener());
        });
    });
    return {
        ...store,
        subscribe: listener => {
            listeners.add(listener);
            return () => listeners.delete(listener);
        }
    };
}
