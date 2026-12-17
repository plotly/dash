module.exports = config => {
    config.set({
        frameworks: ['mocha', 'webpack'],

        plugins: [
            'karma-webpack',
            'karma-mocha',
            'karma-chrome-launcher'
        ],
        preprocessors: {
            // add webpack as preprocessor
            'tests/**/*.{js,ts}': ['webpack']
        },
        files: [
            'node_modules/regenerator-runtime/runtime.js',
            'node_modules/react/umd/react.development.js',
            'node_modules/react-dom/umd/react-dom.development.js',
            'node_modules/prop-types/prop-types.js',
            'tests/**/*.{js,ts}'
        ],
        reporters: ["progress"],
        browsers: ["Chrome"],
        webpack: require('./webpack.test.config.js')[0],
        client: {
            mocha: {
                timeout: 5000
            }
        }
    });
}
