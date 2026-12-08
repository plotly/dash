import React from 'react';

type Props = {
    id?: string;
    'aria-expanded'?: boolean;
    'data-row-id'?: string;
};

/**
 * Component with props whose names are not valid Python identifiers
 */
const HyphenatedPropsComponent = (props: Props) => (
    <div
        id={props.id}
        aria-expanded={props['aria-expanded']}
        data-row-id={props['data-row-id']}
    />
);

export default HyphenatedPropsComponent;
