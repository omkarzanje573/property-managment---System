npm install -D vite @vitejs/plugin-reactimport React, { Component } from 'react';

class ComponentDidMountDemo extends Component {
  constructor(props) {
    super(props);
    this.state = {
      keyPressed: 'Press any key',
    };

    this.handleKeyDown = this.handleKeyDown.bind(this);
  }

  componentDidMount() {
    document.addEventListener('keydown', this.handleKeyDown);
  }

  componentWillUnmount() {
    document.removeEventListener('keydown', this.handleKeyDown);
  }

  handleKeyDown(event) {
    this.setState({ keyPressed: `You pressed: ${event.key}` });
  }

  render() {
    return (
      <div>
        <h2>ComponentDidMount Demo</h2>
        <p>{this.state.keyPressed}</p>
      </div>
    );
  }
}

export default ComponentDidMountDemo;
