{
  description = "Landin-OS: capability-native self-hosting OS in Landin atop raw seL4";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    landin.url = "path:/home/jan/src/Landin";
  };

  outputs = { self, nixpkgs, landin }:
    let
      system = "aarch64-linux";
      pkgs = import nixpkgs { inherit system; };
      pythonEnv = pkgs.python3.withPackages (ps: with ps; [
        jinja2
        pyelftools
        pyyaml
        ply
        pyfdt
        six
        sortedcontainers
        lxml
        typing-extensions
        libarchive-c
      ]);
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        packages = [
          landin.packages.${system}.default
          pkgs.qemu
          pkgs.cmake
          pkgs.ninja
          pkgs.dtc
          pkgs.cpio
          pkgs.gnumake
          pkgs.git
          pkgs.libxml2
          pkgs.ncurses
          pkgs.gcc
          pkgs.binutils
          pythonEnv
        ];

        shellHook = ''
          export LANDIN_OS_ROOT="$PWD"
        '';
      };
    };
}
