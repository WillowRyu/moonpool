"""Run the T39 loader scenarios on the owned simulator and export the report.

`--run first` removes the loader app with its data and installs the build, so
every binding is new. `--run repeat` starts the same installation again. Both
make the simulator trust the certificate authority of the image fixture.
Requires local-results/ios-ownership.json (see simulator.py) and the build
metadata from build_t39.py. Never targets a simulator the record does not own.
"""
import json
import shutil

from build_t39 import APP, METADATA
from simulator import InstalledApp, requested_run
from t39_fixture import Fixture
from t39_image_fixture import IDENTITY, ImageFixture


def main():
    app = InstalledApp(dict.fromkeys(['first', 'repeat'], (APP, METADATA)), requested_run(__doc__))
    fixture, images = Fixture(), ImageFixture()
    app.simctl('keychain', 'add-root-cert', str(IDENTITY.with_name('ca.pem')))
    shutil.copyfile(IDENTITY, app.documents / 't39-client.p12')
    report = app.collect('t39-report.json', '--guarded', fixture.guarded.origin, '--control', fixture.control.origin,
                         '--images', json.dumps(images.ports))
    fixture.close()
    images.close()
    app.export(report | {'fixture': fixture.report(), 'imageFixture': images.report()}, 'loader')


if __name__ == '__main__':
    main()
