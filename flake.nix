{
  description = "Signet: capability-native self-hosting OS in Landin atop raw seL4 (aarch64 & x86_64)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    landin.url = "path:/home/jan/src/Landin";
  };

  outputs = { self, nixpkgs, landin }:
    let
      systems = [ "aarch64-linux" "x86_64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
    in
    {
      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
          crossPkgs =
            if system == "aarch64-linux" then
              [ pkgs.pkgsCross.gnu64.buildPackages.gcc pkgs.pkgsCross.gnu64.buildPackages.binutils ]
            else
              [ pkgs.pkgsCross.aarch64-multiplatform.buildPackages.gcc pkgs.pkgsCross.aarch64-multiplatform.buildPackages.binutils ];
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
          default = pkgs.mkShell {
            hardeningDisable = [ "all" ];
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
            ] ++ crossPkgs;

            shellHook = ''
              export LANDIN_OS_ROOT="$PWD"
            '';
          };
        });
    };
}
