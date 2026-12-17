import {DashLayoutPath, DashComponent, BaseDashProps} from '../types/component';
import {
    getComponentLayout,
    stringifyPath,
    checkDashChildrenUpdate,
    isPathOrDescendant
} from './wrapping';
import {pathOr} from 'ramda';

type SelectDashProps = [DashComponent, BaseDashProps, number, object, string];

interface ChangedPropsRecord {
    hash: number;
    changedProps: Record<string, any>;
    renderType: string;
}

interface Hashes {
    [key: string]: any; // Index signature for string keys with number values
}

const previousHashes: Hashes = {};

const NOT_FIRST_LEVEL_CHILD: [boolean, string[]] = [false, []];

const isFirstLevelPropsChild = (
    updatedPath: string,
    strPath: string,
    descendantPrefix: string
): [boolean, string[]] => {
    if (!isPathOrDescendant(updatedPath, strPath, descendantPrefix)) {
        return NOT_FIRST_LEVEL_CHILD;
    }

    const remainingSegments = updatedPath
        .slice(descendantPrefix.length)
        .split(',');

    const propsCount = remainingSegments.filter(s => s === 'props').length;

    return [propsCount < 2, remainingSegments];
};

function determineChangedProps(
    state: any,
    strPath: string
): ChangedPropsRecord {
    let combinedHash = 0;
    let renderType: any; // Default render type, adjust as needed
    const changedProps: Record<string, any> = {};
    const descendantPrefix = strPath + ',';
    Object.keys(state.layoutHashes).forEach(updatedPath => {
        const [descendant, remainingSegments] = isFirstLevelPropsChild(
            updatedPath,
            strPath,
            descendantPrefix
        );
        if (descendant) {
            const pathHash = state.layoutHashes[updatedPath];
            const previousHash: any = pathOr({}, [updatedPath], previousHashes);
            combinedHash += pathOr(0, ['hash'], pathHash);
            if (previousHash !== pathHash) {
                if (updatedPath !== strPath) {
                    Object.assign(changedProps, {[remainingSegments[1]]: true});
                    renderType = 'components';
                } else {
                    Object.assign(
                        changedProps,
                        pathOr({}, ['changedProps'], pathHash)
                    );
                    renderType = pathOr({}, ['renderType'], pathHash);
                }
                previousHashes[updatedPath] = pathHash;
            }
        }
    });

    return {
        hash: combinedHash,
        changedProps,
        renderType
    };
}

export const selectDashProps = (componentPath: DashLayoutPath) => {
    const strPath = stringifyPath(componentPath);
    let lastLayout: any;
    let lastHashes: any;
    let last: SelectDashProps;
    return (state: any): SelectDashProps => {
        // Most dispatches (callback bookkeeping, loading state) touch neither,
        // and the equality function would keep the previous selection anyway.
        if (state.layout === lastLayout && state.layoutHashes === lastHashes) {
            return last;
        }
        lastLayout = state.layout;
        lastHashes = state.layoutHashes;
        const c = getComponentLayout(componentPath, state);
        // Layout hashes records the number of times a path has been updated.
        // sum with the parents hash (match without the last ']') to get the real hash
        // Then it can be easily compared without having to compare the props.
        let hash;
        if (checkDashChildrenUpdate(c)) {
            hash = determineChangedProps(state, strPath);
        } else {
            hash = state.layoutHashes[strPath];
        }
        let h = 0;
        let changedProps: object = {};
        let renderType = '';
        if (hash) {
            h = hash['hash'];
            changedProps = hash['changedProps'];
            renderType = hash['renderType'];
        }
        last = [c, c?.props, h, changedProps, renderType];
        return last;
    };
};

export function selectDashPropsEqualityFn(
    [_, __, hash]: SelectDashProps,
    [___, ____, previousHash]: SelectDashProps
) {
    // Only need to compare the hash as any change is summed up
    return hash === previousHash;
}

export function selectConfig(state: any) {
    return state.config;
}
