<?php

use Illuminate\Config\Repository;
use Illuminate\Container\Container;

beforeEach(function () {
    $this->previousContainer = Container::getInstance();
    $container = new Container;
    $container->instance('config', new Repository);
    Container::setInstance($container);
});

afterEach(function () {
    Container::setInstance($this->previousContainer);
});

it('preserves the default data path', function () {
    expect(base_configuration_dir())->toBe('/data/coolify')
        ->and(application_configuration_dir())->toBe('/data/coolify/applications');
});

it('uses the configured path for resources and ownership without accepting siblings', function () {
    config(['constants.coolify.base_config_path' => '/var/lib/coolify///']);

    expect(base_configuration_dir())->toBe('/var/lib/coolify')
        ->and(database_configuration_dir())->toBe('/var/lib/coolify/databases')
        ->and(service_configuration_dir())->toBe('/var/lib/coolify/services')
        ->and(backup_dir())->toBe('/var/lib/coolify/backups')
        ->and(metrics_dir())->toBe('/var/lib/coolify/metrics')
        ->and(shouldChangeOwnership('/var/lib/coolify/applications'))->toBeTrue()
        ->and(shouldChangeOwnership('/var/lib'))->toBeFalse()
        ->and(shouldChangeOwnership('/var/lib/coolify-other'))->toBeFalse()
        ->and(shouldChangeOwnership('/var/lib/coolify/../other'))->toBeFalse();
});

it('refuses unsafe configured paths', function (string $path) {
    config(['constants.coolify.base_config_path' => $path]);

    expect(fn () => base_configuration_dir())->toThrow(InvalidArgumentException::class);
})->with(['', '/', '/var', '/var/lib', '../coolify', '/var/lib/../coolify', '/etc/coolify', '/var/lib/coolify;id', '/var/lib/coolify data']);
