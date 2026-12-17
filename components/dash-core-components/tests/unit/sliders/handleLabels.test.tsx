import React from 'react';
import {render, screen} from '@testing-library/react';
import RangeSlider from '../../../src/components/RangeSlider';
import Slider from '../../../src/components/Slider';

global.ResizeObserver = jest.fn().mockImplementation(() => ({
    observe: jest.fn(),
    unobserve: jest.fn(),
    disconnect: jest.fn(),
})) as unknown as typeof ResizeObserver;

describe('Slider handle labels', () => {
    it('labels RangeSlider handles and preserves fallback labels', async () => {
        render(
            <>
                <RangeSlider
                    id="labeled-range"
                    value={[10, 20]}
                    handle_labels={['Years, from', 'Years, to']}
                    setProps={jest.fn()}
                />
                <RangeSlider
                    id="partial-range"
                    value={[10, 20]}
                    handle_labels={['Years, from']}
                    setProps={jest.fn()}
                />
                <RangeSlider
                    id="default-range"
                    value={[10, 20]}
                    setProps={jest.fn()}
                />
            </>
        );

        expect(
            await screen.findAllByRole('slider', {name: 'Years, from'})
        ).toHaveLength(2);
        expect(
            screen.getByRole('slider', {name: 'Years, to'})
        ).toBeInTheDocument();
        expect(screen.getAllByRole('slider', {name: 'Minimum'})).toHaveLength(
            1
        );
        expect(screen.getAllByRole('slider', {name: 'Maximum'})).toHaveLength(
            2
        );
    });

    it('maps Slider handle_label without changing the default', async () => {
        render(
            <>
                <Slider
                    id="labeled-slider"
                    value={10}
                    handle_label="Year"
                    setProps={jest.fn()}
                />
                <Slider id="default-slider" value={10} setProps={jest.fn()} />
            </>
        );

        const sliders = await screen.findAllByRole('slider');
        expect(sliders).toHaveLength(2);
        expect(sliders[0]).toHaveAttribute('aria-label', 'Year');
        expect(sliders[1]).not.toHaveAttribute('aria-label');
    });

    it('keeps default labels for blank entries', async () => {
        render(
            <>
                <RangeSlider
                    id="blank-range"
                    value={[10, 20]}
                    handle_labels={['', '   ']}
                    setProps={jest.fn()}
                />
                <RangeSlider
                    id="three-range"
                    value={[10, 20, 30]}
                    handle_labels={['First']}
                    setProps={jest.fn()}
                />
                <Slider
                    id="blank-slider"
                    value={10}
                    handle_label="  "
                    setProps={jest.fn()}
                />
            </>
        );

        const sliders = await screen.findAllByRole('slider');
        expect(sliders.map(s => s.getAttribute('aria-label'))).toEqual([
            'Minimum',
            'Maximum',
            'First',
            'Value 2 of 3',
            'Value 3 of 3',
            null,
        ]);
    });
});
