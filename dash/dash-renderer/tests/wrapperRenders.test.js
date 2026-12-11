import {expect} from 'chai';
import {after, before, describe, it} from 'mocha';
import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {Provider} from 'react-redux';
import {applyMiddleware, createStore} from 'redux';
import thunk from 'redux-thunk';
import {createReducer} from '../src/reducers/reducer';
import {coalescedStore} from '../src/utils/coalescedStore';
import DashWrapper from '../src/wrapper/DashWrapper';
import ComponentErrorBoundary from '../src/components/error/ComponentErrorBoundary.react';

const N = 50;
const leaf = i => ({
    namespace: 'wr_ns',
    type: 'Leaf',
    props: {id: `leaf-${i}`, children: `${i}`}
});

describe('DashWrapper renders', () => {
    let container;
    let root;
    let store;
    let renders = 0;
    const boundaryRender = ComponentErrorBoundary.prototype.render;

    before(() => {
        window.wr_ns = {
            Leaf: ({id, children}) => <span id={id}>{children}</span>,
            Box: ({children}) => <div>{children}</div>
        };
        window.IS_REACT_ACT_ENVIRONMENT = true;
        // Every DashWrapper render renders its error boundary.
        ComponentErrorBoundary.prototype.render = function (...args) {
            renders++;
            return boundaryRender.apply(this, args);
        };
        const children = Array.from({length: N}, (_, i) => leaf(i));
        store = createStore(
            createReducer(),
            {
                config: {props_check: false, children_props: {}},
                layout: {
                    components: {
                        namespace: 'wr_ns',
                        type: 'Box',
                        props: {children}
                    }
                }
            },
            applyMiddleware(thunk)
        );
        container = document.createElement('div');
        document.body.appendChild(container);
        root = createRoot(container);
        act(() => {
            root.render(
                <Provider store={coalescedStore(store)}>
                    <DashWrapper componentPath={['components']} />
                </Provider>
            );
        });
    });

    after(() => {
        ComponentErrorBoundary.prototype.render = boundaryRender;
        act(() => root.unmount());
        container.remove();
    });

    // Async act so the coalesced notification, a microtask, reaches React.
    const setFirstChild = async text => {
        const {children} = store.getState().layout.components.props;
        await act(async () => {
            store.dispatch({
                type: 'ON_PROP_CHANGE',
                payload: {
                    itempath: ['components'],
                    props: {
                        children: [
                            {
                                ...children[0],
                                props: {id: 'leaf-0', children: text}
                            },
                            ...children.slice(1)
                        ]
                    },
                    renderType: 'callback'
                }
            });
        });
    };

    it('re-renders only the child that changed, not its siblings', async () => {
        expect(container.querySelectorAll('span')).to.have.length(N);
        // The first update still re-renders every child: the parent stops
        // passing them the fresh render marker it gave them on mount.
        await setFirstChild('x');
        renders = 0;
        await setFirstChild('y');
        expect(container.querySelector('#leaf-0').textContent).to.equal('y');
        // A couple of renders each for the container and the changed child.
        // Rendering every sibling again would add N more.
        expect(renders).to.be.below(10);
    });
});
