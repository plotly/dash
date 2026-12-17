import {expect} from 'chai';
import {describe, it} from 'mocha';
import {createStore} from 'redux';
import {coalescedStore} from '../src/utils/coalescedStore';

const counter = () => createStore((n = 0, a) => (a.type === 'inc' ? n + 1 : n));

describe('coalescedStore', () => {
    it('notifies once after a burst of dispatches, with the final state', async () => {
        const store = coalescedStore(counter());
        const seen = [];
        store.subscribe(() => seen.push(store.getState()));
        store.dispatch({type: 'inc'});
        store.dispatch({type: 'inc'});
        store.dispatch({type: 'inc'});
        expect(seen).to.deep.equal([]);
        await Promise.resolve();
        expect(seen).to.deep.equal([3]);
    });

    it('stops notifying after unsubscribe', async () => {
        const store = coalescedStore(counter());
        let calls = 0;
        const unsubscribe = store.subscribe(() => calls++);
        unsubscribe();
        store.dispatch({type: 'inc'});
        await Promise.resolve();
        expect(calls).to.equal(0);
    });

    it('flush notifies right away, and only once per burst', async () => {
        const store = coalescedStore(counter());
        const seen = [];
        store.subscribe(() => seen.push(store.getState()));
        store.dispatch({type: 'inc'});
        store.flush();
        expect(seen).to.deep.equal([1]);
        store.flush();
        await Promise.resolve();
        expect(seen).to.deep.equal([1]);
    });
});
