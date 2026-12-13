pipeline {
    agent any
    options {
        skipDefaultCheckout()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10', artifactNumToKeepStr: '5'))
        timeout(time: 95, unit: 'MINUTES')
    }
    parameters {
        booleanParam(name: 'LOAD_ONLY', defaultValue: false, description: 'Test deployed main without release')
        choice(name: 'LOAD_PROFILE', choices: ['CI', 'Stress'], description: 'Post-deploy JMeter profile')
        booleanParam(name: 'DEMO_LOAD_FAILURE', defaultValue: false, description: 'Demonstrate gate failure with p95 limit 0 ms')
        string(name: 'ROLLBACK_SHA', defaultValue: '', description: 'Previous published SHA, empty for release')
        booleanParam(name: 'DEMO_CRITICAL', defaultValue: false, description: 'Scan only a legacy image, never publish or deploy')
        choice(name: 'MOEX_TARGET', choices: ['mock', 'live', 'live-with-ca'], description: 'Target application mode')
    }
    environment {
        REPOSITORY = 'ghcr.io/ivan3707/stock-analytics'
    }
    stages {
        stage('Checkout') {
            steps {
                deleteDir()
                checkout scm
                script {
                    env.SOURCE_SHA = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    def previous = params.ROLLBACK_SHA?.trim() ?: ''
                    if (params.LOAD_ONLY && (previous || params.DEMO_CRITICAL)) {
                        error('LOAD_ONLY conflicts with ROLLBACK_SHA and DEMO_CRITICAL')
                    }
                    if (previous && (!(previous ==~ /[0-9a-f]{40}/) || params.DEMO_CRITICAL)) {
                        error('Use one previous full SHA without demo mode')
                    }
                    env.RELEASE_MODE = previous ? 'rollback' : (params.DEMO_CRITICAL ? 'demo' : (params.LOAD_ONLY ? 'load' : 'release'))
                    env.IMAGE_TAG = previous ?: env.SOURCE_SHA
                    env.ROLLBACK = previous ? 'yes' : 'no'
                    env.MOEX_MODE = params.MOEX_TARGET?.startsWith('live') ? 'live' : 'mock'
                    env.MOEX_BASE_URL = env.MOEX_MODE == 'live' ? 'https://iss.moex.com/iss' : 'http://127.0.0.1:8080/iss'
                    env.MOEX_CA_FILE = params.MOEX_TARGET == 'live-with-ca' ? '/app/certs/moex-ca.pem' : ''
                    currentBuild.description = "${env.RELEASE_MODE} ${env.IMAGE_TAG}"
                }
            }
        }
        stage('Check Engines') {
            options { timeout(time: 2, unit: 'MINUTES') }
            steps {
                sh '''
                    set -eu
                    build=$(sh scripts/engine.sh build-engine info --format '{{.ID}}')
                    deploy=$(sh scripts/engine.sh deploy-engine info --format '{{.ID}}')
                    echo "Build ID=$build Deploy ID=$deploy"
                    test -n "$build"
                    test -n "$deploy"
                    test "$build" != "$deploy"
                    sh scripts/engine.sh build-engine compose version
                    if [ "$RELEASE_MODE" != load ]; then trivy --version; fi
                '''
            }
        }
        stage('Check GHCR Tag') {
            when { expression { env.RELEASE_MODE == 'release' } }
            options { timeout(time: 1, unit: 'MINUTES') }
            steps {
                withCredentials([usernamePassword(credentialsId: 'ghcr-push', usernameVariable: 'GHCR_USER', passwordVariable: 'GHCR_TOKEN')]) {
                    sh 'sh scripts/publish.sh check'
                }
            }
        }
        stage('Tests') {
            when { expression { env.RELEASE_MODE == 'release' } }
            options { timeout(time: 18, unit: 'MINUTES') }
            stages {
                stage('Prepare Tests') {
                    steps { sh 'sh scripts/ci-tests.sh prepare' }
                }
                stage('Lint') {
                    steps { sh 'sh scripts/ci-tests.sh lint' }
                }
                stage('Unit Tests') {
                    steps { sh 'sh scripts/ci-tests.sh unit' }
                }
                stage('Integration Tests') {
                    steps { sh 'sh scripts/ci-tests.sh integration' }
                }
            }
            post {
                always { sh 'sh scripts/ci-tests.sh cleanup' }
            }
        }
        stage('Docker Build') {
            when { expression { env.RELEASE_MODE == 'release' } }
            options { timeout(time: 12, unit: 'MINUTES') }
            steps {
                sh '''
                    sh scripts/engine.sh build-engine build --load --pull \
                        --label org.opencontainers.image.source=https://github.com/Ivan3707/stock-analytics \
                        --label "org.opencontainers.image.revision=$IMAGE_TAG" \
                        -t "$REPOSITORY:$IMAGE_TAG" .
                '''
            }
        }
        stage('Trivy Security Scan') {
            when { expression { env.RELEASE_MODE in ['release', 'demo'] } }
            options { timeout(time: 16, unit: 'MINUTES') }
            steps {
                script {
                    if (params.DEMO_CRITICAL) {
                        sh '''
                            sh scripts/engine.sh build-engine pull python:3.8-slim-buster
                            sh scripts/scan.sh python:3.8-slim-buster trivy.json
                        '''
                        error('Demo stopped without CRITICAL findings. Check the report.')
                    } else {
                        sh 'sh scripts/scan.sh "$REPOSITORY:$IMAGE_TAG" trivy.json'
                    }
                }
            }
            post {
                always { archiveArtifacts artifacts: 'trivy.json', allowEmptyArchive: true }
            }
        }
        stage('Push to GHCR') {
            when { expression { env.RELEASE_MODE == 'release' } }
            options { timeout(time: 8, unit: 'MINUTES') }
            steps {
                withCredentials([usernamePassword(credentialsId: 'ghcr-push', usernameVariable: 'GHCR_USER', passwordVariable: 'GHCR_TOKEN')]) {
                    sh 'sh scripts/publish.sh'
                }
            }
        }
        stage('Deploy or Rollback') {
            when { expression { env.RELEASE_MODE in ['release', 'rollback'] } }
            options { timeout(time: 10, unit: 'MINUTES') }
            steps {
                withCredentials([
                    usernamePassword(credentialsId: 'ghcr-pull', usernameVariable: 'GHCR_USER', passwordVariable: 'GHCR_TOKEN'),
                    string(credentialsId: 'prod-postgres-password', variable: 'POSTGRES_PASSWORD')
                ]) {
                    sh '''
                        set +x
                        if [ "$ROLLBACK" = yes ]; then
                            sh scripts/rollback.sh "$IMAGE_TAG"
                        else
                            sh scripts/deploy.sh
                        fi
                    '''
                }
            }
        }
        stage('Smoke Test') {
            when { expression { env.RELEASE_MODE in ['release', 'load'] } }
            options { timeout(time: 1, unit: 'MINUTES') }
            steps { sh 'sh scripts/smoke_test.sh' }
        }
        stage('Load Test') {
            when { expression { env.RELEASE_MODE in ['release', 'load'] } }
            steps {
                timeout(time: 30, unit: 'MINUTES') {
                    script {
                        withEnv(["LOAD_PROFILE=${params.LOAD_PROFILE ?: 'CI'}",
                                 "LOAD_DEMO=${params.DEMO_LOAD_FAILURE ? 'yes' : 'no'}"]) {
                            sh 'sh scripts/load-test.sh run'
                        }
                    }
                }
            }
            post {
                always {
                    script {
                        int collected = sh(script: 'sh scripts/load-test.sh collect', returnStatus: true)
                        archiveArtifacts artifacts: 'load-testing/results/**', allowEmptyArchive: false
                        if (collected != 0) {
                            echo 'Incomplete load diagnostics'
                            if (currentBuild.currentResult == 'SUCCESS') {
                                error('Unable to collect load results')
                            }
                        }
                    }
                }
                cleanup {
                    script {
                        int cleaned = sh(script: 'sh scripts/load-test.sh cleanup', returnStatus: true)
                        if (cleaned != 0) {
                            echo 'Check load cleanup and production health'
                            if (currentBuild.currentResult == 'SUCCESS') {
                                error('Cleanup or production health check failed')
                            }
                        }
                    }
                }
            }
        }
    }
}
