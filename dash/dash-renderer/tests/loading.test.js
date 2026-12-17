import {expect} from 'chai';
import {describe, it} from 'mocha';
import loading from '../src/reducers/loading';

const load = (i, property = 'children') => ({
    path: ['props', 'children', i],
    property,
    id: `c${i}`
});
const key = i => JSON.stringify(['props', 'children', i]);

describe('loading reducer', () => {
    it('adds each output once without touching the previous state', () => {
        const before = loading({}, {type: 'LOADING', payload: [load(0)]});
        const snapshot = JSON.stringify(before);
        const after = loading(before, {
            type: 'LOADING',
            payload: [load(0), load(0, 'style'), load(1)]
        });
        expect(JSON.stringify(before)).to.equal(snapshot);
        expect(after[key(0)].map(l => l.property)).to.deep.equal([
            'children',
            'style'
        ]);
        expect(after[key(1)]).to.have.length(1);
    });

    it('removes only the loaded property', () => {
        const state = loading(
            {},
            {type: 'LOADING', payload: [load(0), load(0, 'style')]}
        );
        const after = loading(state, {type: 'LOADED', payload: [load(0)]});
        expect(after[key(0)].map(l => l.property)).to.deep.equal(['style']);
        expect(state[key(0)]).to.have.length(2);
    });
});
