import {includes} from 'ramda';

import {LoadingPayload} from '../actions/loading';

type LoadingState = {
    [k: string]: LoadingPayload[];
};

type LoadingAction = {
    type: 'LOADING' | 'LOADED';
    payload: LoadingPayload;
};

export default function loading(
    state: LoadingState = {},
    action: LoadingAction
) {
    if (!action.payload?.length) {
        return state;
    }
    switch (action.type) {
        case 'LOADED': {
            const next = {...state};
            action.payload.forEach(load => {
                const key = JSON.stringify(load.path);
                next[key] = (next[key] || []).filter(
                    (loading: any) => loading.property !== load.property
                );
            });
            return next;
        }
        case 'LOADING': {
            const next = {...state};
            action.payload.forEach(load => {
                const key = JSON.stringify(load.path);
                const prev: any[] = next[key] || [];
                if (!includes(load, prev)) {
                    next[key] = [...prev, load];
                }
            });
            return next;
        }
        default:
            return state;
    }
}
